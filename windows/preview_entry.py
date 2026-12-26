"""Windowed PyInstaller entry point for Windows settings and scheduled work."""
from __future__ import annotations

import ctypes
import http.client
import json
import os
import platform
import struct
import sys
import tempfile
import threading
import urllib.parse
from pathlib import Path

NAME = 'PaperDrop for Windows'


def _notify(message, *, error=False):
    stream = sys.stderr if error else sys.stdout
    if stream is not None:
        print(message, file=stream, flush=True)
    elif sys.platform == 'win32':
        message_box = ctypes.WinDLL('user32', use_last_error=True).MessageBoxW
        message_box.argtypes = (ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint32)
        message_box.restype = ctypes.c_int
        # A windowed executable has no stderr; surface startup errors natively.
        message_box(None, message, NAME, (0x10 if error else 0x40) | 0x10000)


def _require_windows(*, smoke=False):
    if sys.platform != 'win32':
        raise RuntimeError('PaperDrop requires Windows 11 x64.')
    version = sys.getwindowsversion()
    if (platform.machine().upper() not in ('AMD64', 'X86_64') or struct.calcsize('P') != 8
            or (not smoke and (version.build < 22000 or version.product_type != 1))):
        raise RuntimeError('PaperDrop requires Windows 11 x64.')
    return version


def _pillow_version():
    from PIL import Image, __version__ as pillow_version
    from paperdrop.compatibility import runtime_issue

    issue = runtime_issue(sys.version_info, pillow_version)
    if issue:
        raise RuntimeError(issue)
    Image.new('RGB', (1, 1)).load()  # exercise Pillow's loaded native core
    return pillow_version


def _check_assets():
    from paperdrop.ui import make_server

    # The same HTTP handler as the real UI, with all mutation and config routes
    # disabled. Direct http.client (no proxy, no external/network source access).
    server, url = make_server(None, 0, windows_schedule=True, read_only=True)
    target = urllib.parse.urlsplit(url)
    with server:
        thread = threading.Thread(target=server.serve_forever, kwargs={'poll_interval': 0.05}, daemon=True)
        thread.start()
        try:
            def get(path, *, authenticated=True, headers=None):
                connection = http.client.HTTPConnection(target.hostname, target.port, timeout=5)
                try:
                    connection.request('GET', path + ('?' + target.query if authenticated else ''),
                                       headers=headers or {})
                    reply = connection.getresponse()
                    return reply.status, reply.headers, reply.read()
                finally:
                    connection.close()

            if get('/', authenticated=False)[0] != 403 or get('/', headers={'Host': 'example.invalid'})[0] != 403:
                raise RuntimeError('The loopback UI did not reject missing-token or invalid-Host requests.')
            status, headers, html = get('/')
            if (status != 200 or not headers.get('Content-Security-Policy')
                    or b'data-ui-mode="windows"' not in html or b'__PRESETS__' in html):
                raise RuntimeError('Could not read the protected Windows settings page.')
            assets = {'ui.html': len(html)}
            for font in ('source-han-sans-cn.woff2', 'noto-serif-sc.woff2'):
                path = '/assets/fonts/' + font
                if (path + '?' + target.query).encode('ascii') not in html:
                    raise RuntimeError('Settings page does not reference bundled font: ' + font)
                status, headers, data = get(path)
                if status != 200 or headers.get_content_type() != 'font/woff2' or not data.startswith(b'wOF2'):
                    raise RuntimeError('Could not read bundled font: ' + font)
                assets[font] = len(data)
            return assets
        finally:
            server.shutdown()
            thread.join()


def _inspect_bundle(report):
    from paperdrop import __version__
    from paperdrop.platforms import detect_platform
    from paperdrop.platforms.windows import DesktopWallpaper, Windows

    report['version'] = __version__
    # A Windows Server CI runner can verify bundle contents but cannot stand in
    # for the Windows 11 interactive desktop that the GUI requires.
    version = _require_windows(smoke=True)
    report['windows_build'] = version.build
    report['windows_workstation'] = version.product_type == 1
    if not report['frozen'] or not getattr(sys, '_MEIPASS', None):
        raise RuntimeError('Expected a frozen PyInstaller bundle.')
    report['pillow_version'] = _pillow_version()
    adapter = detect_platform()
    if not isinstance(adapter, Windows) or not isinstance(adapter.desktop, DesktopWallpaper):
        raise RuntimeError('Windows wallpaper adapter not selected.')
    report['platform'] = adapter.name
    report['assets'] = _check_assets()


def _smoke_report(path):
    if not path.is_absolute():
        if sys.stderr is not None:
            print('--smoke-report requires an absolute path.', file=sys.stderr)
        return 2
    report = {'ok': False, 'name': NAME, 'frozen': bool(getattr(sys, 'frozen', False))}
    try:
        _inspect_bundle(report)
        report['ok'] = True
    except Exception as error:
        report['error'] = '%s: %s' % (type(error).__name__, error)
    return _publish_report(path, report)


def _publish_report(path, report):
    temp = None
    try:
        with tempfile.NamedTemporaryFile('w', dir=path.parent, prefix='.paperdrop-smoke-',
                                         encoding='utf-8', delete=False) as handle:
            temp = Path(handle.name)
            json.dump(report, handle, ensure_ascii=False, indent=2)
            handle.write('\n')
        os.replace(temp, path)
    except OSError as error:
        if temp is not None:
            try:
                temp.unlink(missing_ok=True)
            except OSError:
                pass
        if sys.stderr is not None:
            print('Cannot write smoke report to %s: %s' % (path, error), file=sys.stderr)
        # Keep this mode noninteractive even if the caller supplied an unusable path.
        return 2
    return 0 if report['ok'] else 1


def _schedule_smoke_report(path):
    from paperdrop.platforms.windows_scheduler import smoke, smoke_error

    if not path.is_absolute():
        return 2
    fields = ('registered', 'executed', 'pause_verified', 'resume_verified', 'removed')
    report = dict.fromkeys(('ok', *fields), False)
    try:
        _require_windows(smoke=True)
    except RuntimeError as error:
        report['error'] = str(error)
    else:
        try:
            smoke(report, path.parent)
            report['ok'] = all(report[key] for key in fields)
        except Exception as error:
            # No private paths, task XML, account names, or platform stderr in CI.
            report['error'] = smoke_error(error)
    return _publish_report(path, report)


def _noninteractive(args):
    from paperdrop.platforms import windows_runtime, windows_scheduler

    mode = args[0]
    if mode == '--schedule-smoke-report':
        return _schedule_smoke_report(Path(args[1])) if len(args) == 2 else 2
    if mode == windows_scheduler.SMOKE_CHILD:
        if len(args) != 3:
            return 2
        try:
            _require_windows(smoke=True)
            return windows_scheduler.smoke_child(Path(args[1]), args[2])
        except Exception:
            return 1  # Scheduler/parent verifies the exit code and receipt.
    if len(args) != 1:
        return 2
    operation = 'remove' if mode == '--remove-schedule' else 'run'
    try:
        _require_windows(smoke=operation == 'remove')  # support Windows Server CI cleanup
    except Exception as error:
        if sys.platform == 'win32':
            windows_runtime.record_diagnostic(operation, 'failed', str(error))
        return 1
    return windows_runtime.remove_schedule() if operation == 'remove' else windows_runtime.scheduled_run()


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) == 2 and args[0] == '--smoke-report':
        return _smoke_report(Path(args[1]))
    if args and args[0] in {'--schedule-smoke-report', '--schedule-smoke-child', '--scheduled-run', '--remove-schedule'}:
        return _noninteractive(args)
    try:
        if args == ['--version']:
            from paperdrop import __version__
            _notify('%s %s' % (NAME, __version__))
            return 0
        if args:
            raise ValueError('Usage: launch without arguments, or use --version, --remove-schedule, '
                             '--smoke-report ABSOLUTE_PATH or --schedule-smoke-report ABSOLUTE_PATH.')
        _require_windows()
        _pillow_version()
        from paperdrop.ui import serve
        return serve(port=0)  # use an available loopback port; never start an updater
    except (Exception, SystemExit) as error:
        _notify('PaperDrop 设置无法启动 / Could not open PaperDrop settings:\n%s' % error, error=True)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())