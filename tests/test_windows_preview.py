"""Windows Preview regression tests; no Windows desktop or remote feeds needed."""
import contextlib
import ctypes as ct
import errno
import http.client
import importlib.util
import io
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import threading
import types
import unittest
from urllib.parse import urlsplit
from unittest import mock

from support import FakeFetcher, ROOT, SRC, make_image, manifest_for

from paperdrop import cli, config, lock, paths, ui
from paperdrop.cache import Cache
from paperdrop.errors import BusyError, PlatformError
from paperdrop.platforms import detect_platform
from paperdrop.platforms import windows
from paperdrop.state import State


SOURCE = 'https://example.test/desk.json'
IMAGE = 'https://example.test/image.jpg'
ENTRY = ROOT / 'windows' / 'preview_entry.py'


class Desktop:
    def __init__(self):
        self.applied = []
        self.current = None
        self.change_effective = True
        self.failure = None

    def set_wallpaper(self, path):
        self.applied.append(path)
        if self.failure is not None:
            raise self.failure
        if self.change_effective:
            self.current = path

    def get_wallpaper(self):
        return self.current


class WindowsRuntimeTests(unittest.TestCase):
    def test_detects_windows_without_probing_xfce(self):
        never = mock.Mock(side_effect=AssertionError('must not probe Xfce'))
        with mock.patch.object(sys, 'platform', 'win32'):
            self.assertIsInstance(detect_platform(which=never), windows.Windows)
        never.assert_not_called()

    def test_com_calls_use_unicode_slots_and_release_resources(self):
        value = ct.create_unicode_buffer(r'C:\用户 目录\壁纸.png')
        received = []
        status = [0, 0]
        release = ct.CFUNCTYPE(ct.c_uint32, ct.c_void_p)(lambda obj: received.append('release') or 0)

        def set_(obj, monitor, path):
            received.append((monitor, path))
            return status[0]

        def get_(obj, monitor, out):
            received.append(monitor)
            out[0] = ct.addressof(value)
            return status[1]

        setter = ct.CFUNCTYPE(windows.HRESULT, ct.c_void_p, ct.c_wchar_p, ct.c_wchar_p)(set_)
        getter = ct.CFUNCTYPE(windows.HRESULT, ct.c_void_p, ct.c_wchar_p, ct.POINTER(ct.c_void_p))(get_)
        vtable = (ct.c_void_p * 5)(None, None, *[ct.cast(f, ct.c_void_p) for f in (release, setter, getter)])
        instance = ct.cast(vtable, ct.c_void_p)

        ole = mock.Mock()
        ole.CoInitializeEx.return_value = 1  # S_FALSE still requires one CoUninitialize

        def create(clsid, outer, context, iid, out):
            self.assertIsNone(outer)
            self.assertEqual(context, 0x5)
            ct.cast(out, ct.POINTER(ct.c_void_p))[0] = ct.addressof(instance)
            return 0

        ole.CoCreateInstance.side_effect = create
        with mock.patch.object(ct, 'WinDLL', return_value=ole, create=True), \
                mock.patch.object(ct, 'WINFUNCTYPE', ct.CFUNCTYPE, create=True):
            desktop = windows.DesktopWallpaper()
            desktop.set_wallpaper(value.value)
            self.assertEqual(desktop.get_wallpaper(), value.value)
            status[1] = 1
            self.assertIsNone(desktop.get_wallpaper())  # mixed monitors/slideshow, not confirmation
            status[0] = -2147024891
            with self.assertRaisesRegex(PlatformError, '0x80070005'):
                desktop.set_wallpaper(value.value)
        self.assertEqual(received, [(None, value.value), 'release', None, 'release', None, 'release',
                                    (None, value.value), 'release'])
        self.assertEqual(ole.CoTaskMemFree.call_count, 2)
        self.assertEqual(ole.CoUninitialize.call_count, 4)

    def test_preview_commands_fail_without_io(self):
        with mock.patch.object(sys, 'platform', 'win32'), mock.patch.object(cli, '_load') as load:
            for command in ('install', 'uninstall', 'pause', 'resume', 'watch', 'upgrade', 'apply-cached'):
                with self.subTest(command=command), contextlib.redirect_stdout(io.StringIO()) as output:
                    self.assertNotEqual(cli.main(['--json', command]), 0)
                    self.assertFalse(json.loads(output.getvalue())['ok'])
        load.assert_not_called()

    def test_windows_lock_always_uses_byte_zero_and_only_contention_is_busy(self):
        crt = mock.Mock(LK_NBLCK=2, LK_UNLCK=0)
        handle = mock.Mock()
        handle.fileno.return_value = 8
        lock._lock_windows(handle, crt, acquire=True)
        lock._lock_windows(handle, crt, acquire=False)
        self.assertEqual(handle.seek.call_args_list, [mock.call(0), mock.call(0)])
        self.assertEqual(crt.locking.call_args_list, [mock.call(8, 2, 1), mock.call(8, 0, 1)])
        crt.locking.side_effect = OSError(errno.EACCES, 'locked')
        with self.assertRaises(BusyError):
            lock._lock_windows(handle, crt, acquire=True)
        crt.locking.side_effect = OSError(errno.EIO, 'I/O failure')
        with self.assertRaises(OSError):
            lock._lock_windows(handle, crt, acquire=True)

    def test_lock_contends_between_processes_and_is_released_after_exception(self):
        with tempfile.TemporaryDirectory(prefix='纸落 lock ') as directory:
            location = pathlib.Path(directory) / '锁.lock'
            code = ('import sys\nfrom paperdrop.lock import FileLock\nfrom paperdrop.errors import BusyError\n'
                    'try:\n with FileLock(sys.argv[1]): pass\nexcept BusyError: sys.exit(4)')
            def child():
                return subprocess.run([sys.executable, '-B', '-c', code, str(location)],
                                      env=dict(os.environ, PYTHONPATH=str(SRC)), timeout=10,
                                      capture_output=True, text=True)
            with self.assertRaisesRegex(RuntimeError, 'abort'):
                with lock.FileLock(location):
                    busy = child()
                    self.assertEqual(busy.returncode, 4, busy.stderr)
                    raise RuntimeError('abort')
            free = child()
            self.assertEqual(free.returncode, 0, free.stderr)

    def test_windows_paths_keep_unicode_absolute_and_config_relative_overrides(self):
        env = {'LOCALAPPDATA': r'C:\Users\纸 落\AppData\Local'}
        # Give this module Windows path semantics without changing pathlib/os
        # for the entire Linux process.
        pure = types.SimpleNamespace(Path=pathlib.PureWindowsPath)
        with mock.patch.object(paths, 'os', types.SimpleNamespace(name='nt', environ=env)), \
                mock.patch.object(paths, 'pathlib', pure), \
                mock.patch.object(paths, 'expand_path', pathlib.PureWindowsPath), \
                mock.patch.object(config, 'os', types.SimpleNamespace(name='nt')):
            base = pathlib.PureWindowsPath(env['LOCALAPPDATA'], 'PaperDrop')
            self.assertEqual(paths.default_config_file(), base / 'config.json')
            settings = config.validate({'source': {'url': SOURCE}, 'cache_dir': '自定义 缓存'})
            resolved = paths.Paths.from_config(settings, r'D:\其他 设置\配置.json')
            self.assertEqual(resolved.cache_dir, pathlib.PureWindowsPath(r'D:\其他 设置\自定义 缓存'))
            self.assertEqual(resolved.state_file, base / 'state.json')
            self.assertEqual(resolved.lock_file, base / 'paperdrop.lock')
            for ambiguous in (r'D:cache', r'\cache'):
                with self.assertRaisesRegex(config.ConfigError, 'Ambiguous'):
                    paths._absolute_user_path(ambiguous, base)
            env.update(PAPERDROP_HOME=r'D:\测试 用户', PAPERDROP_CONFIG='选择.json')
            self.assertEqual(paths.default_config_file(), pathlib.PureWindowsPath(r'D:\测试 用户\PaperDrop\选择.json'))


class WindowsSettingsTests(unittest.TestCase):
    def setUp(self):
        home = pathlib.Path(self.enterContext(tempfile.TemporaryDirectory(prefix='纸落 Win Preview ')))
        self.enterContext(mock.patch.dict(os.environ, {'HOME': str(home), 'PAPERDROP_HOME': str(home)}))
        self.config_file = home / '设置 目录' / 'config.json'
        self.server, url = ui.make_server(self.config_file, 0, manual_only=True)
        self.target = urlsplit(url)
        self.worker = threading.Thread(target=self.server.serve_forever, kwargs={'poll_interval': 0.01}, daemon=True)
        self.worker.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.worker.join, 3)
        self.addCleanup(self.server.shutdown)
        self.no_scheduler = self.enterContext(mock.patch.object(ui, '_run_cli', side_effect=AssertionError('no subprocess')))
        self.addCleanup(self.no_scheduler.assert_not_called)

    def request(self, path, body=None, *, token=True, headers=None):
        connection = http.client.HTTPConnection(self.target.hostname, self.target.port, timeout=3)
        try:
            extra = {'Content-Type': 'application/json'} if body is not None else {}
            extra.update(headers or {})
            connection.request('GET' if body is None else 'POST', path + ('?' + self.target.query if token else ''),
                               None if body is None else json.dumps(body), headers=extra)
            reply = connection.getresponse()
            return reply.status, json.loads(reply.read())
        finally:
            connection.close()

    def test_confirmed_flow_reuses_real_checks_and_reports_failures(self):
        image = make_image((1920, 1080))
        manifest = manifest_for(image, width=1920, height=1080)
        adapter = windows.Windows(desktop=Desktop())
        self.assertEqual(self.request('/api/status', token=False)[0], 403)
        self.assertTrue(self.request('/api/status')[1]['onboarding'])
        self.assertNotIn('schedule', self.request('/api/status')[1])
        self.assertEqual(self.request('/api/schedule', {'action': 'resume'})[0], 501)
        self.assertEqual(self.request('/api/run', {'confirm': True, 'source_url': SOURCE})[0], 400)
        with mock.patch.object(ui, '_fetch_source', return_value={
                'payload': manifest, 'content_type': 'application/json', 'status': 200}) as fetch_source:
            self.assertFalse(self.request('/api/check-preview', {'source_url': 'http://example.test/desk.json'})[1]['ok'])
            fetch_source.assert_not_called()
            checked = self.request('/api/check-preview', {'source_url': SOURCE, 'daily_time': 'invalid'})[1]
            self.assertTrue(checked['ok'])
            self.assertFalse(checked['needs_install'])
            self.assertFalse(self.config_file.parent.exists())
            body = {'source_url': SOURCE, 'daily_time': 'invalid', 'onboarding': True}
            self.assertEqual(self.request('/api/apply', body, headers={'Origin': 'https://example.test'})[0], 403)
            saved = self.request('/api/apply', body)[1]
        self.assertTrue(saved['ok'])
        self.assertIsNone(saved['install'])
        self.assertEqual(adapter.desktop.applied, [])
        raw = json.loads(self.config_file.read_text(encoding='utf-8'))
        self.assertEqual(raw['schedule']['daily_time'], '07:35')
        raw['apply'].update(confirm_delay_seconds=0, confirm_attempts=2)
        self.config_file.write_text(json.dumps(raw), encoding='utf-8')
        resolved = paths.Paths.from_config(config.validate(raw), self.config_file)
        request = {'confirm': True, 'source_url': SOURCE}
        fixture = FakeFetcher({SOURCE: manifest, IMAGE: image})
        with mock.patch('paperdrop.platforms.detect_platform', return_value=adapter), \
                mock.patch('paperdrop.fetch.Fetcher.from_config', return_value=fixture):
            self.assertEqual(self.request('/api/run', {'source_url': SOURCE})[0], 400)
            self.assertFalse(self.request('/api/run', dict(request, source_url=IMAGE))[1]['ok'])
            with lock.FileLock(resolved.lock_file):
                self.assertFalse(self.request('/api/run', request)[1]['ok'])
                self.assertEqual(fixture.requests, [])
            success = self.request('/api/run', request)[1]
            self.assertTrue(success['ok'], success)
            current = Cache(resolved.cache_dir).current()
            self.assertEqual(current.read_bytes(), image)
            self.assertEqual(adapter.desktop.applied, [str(current.resolve())])
            self.assertIsNotNone(State(resolved.state_file).load().last_success)
            wrong_image = make_image((1920, 1080), color='blue')
            fixture.responses[IMAGE] = wrong_image
            failed = self.request('/api/run', request)[1]
            self.assertFalse(failed['ok'])
            self.assertIn('SHA-256 mismatch', failed['output'])
            self.assertEqual(len(adapter.desktop.applied), 1)
            fixture.responses[SOURCE] = manifest_for(wrong_image, width=1920, height=1080)
            adapter.desktop.change_effective = False
            failed = self.request('/api/run', request)[1]
            self.assertFalse(failed['ok'])
            self.assertIn('could not be confirmed', failed['output'])
            self.assertEqual(Cache(resolved.cache_dir).current(), current)
            self.assertEqual(adapter.desktop.current, str(current.resolve()))
            adapter.desktop.failure = PlatformError('Windows policy refused the wallpaper')
            self.assertIn('policy refused', self.request('/api/run', request)[1]['output'])

    def test_can_exit_settings_without_touching_configuration(self):
        self.assertEqual(self.request('/api/exit', {}, token=False)[0], 403)
        self.assertEqual(self.request('/api/exit', {}), (200, {'ok': True}))
        self.worker.join(3)
        self.assertFalse(self.worker.is_alive())
        self.assertFalse(self.config_file.parent.exists())


@unittest.skipUnless(ENTRY.is_file(), 'preview launcher is not included in the standard sdist')
class EntryTests(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location('preview_entry_test', ENTRY)
        self.entry = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.entry)
        self.home = pathlib.Path(self.enterContext(tempfile.TemporaryDirectory(prefix='paperdrop smoke 纸 ')))
        self.report = self.home / '预检 范围.json'

    def test_smoke_checks_real_pil_and_loopback_with_simulated_bundle_metadata(self):
        from PIL import __version__ as expected_pillow
        version = types.SimpleNamespace(build=26100, product_type=3)
        with mock.patch.object(sys, 'platform', 'win32'), mock.patch.object(sys, 'frozen', True, create=True), \
                mock.patch.object(sys, '_MEIPASS', str(ROOT), create=True), \
                mock.patch.object(sys, 'stdout', None), mock.patch.object(sys, 'stderr', None), \
                mock.patch.object(self.entry, '_require_windows', return_value=version), \
                mock.patch.object(ui, '_ui_config', side_effect=AssertionError('no user config')), \
                mock.patch.object(ui, '_fetch_source', side_effect=AssertionError('no feeds')), \
                mock.patch.object(windows.DesktopWallpaper, '_desktop', side_effect=AssertionError('no COM')):
            self.assertEqual(self.entry.main(['--smoke-report', str(self.report)]), 0)
        report = json.loads(self.report.read_text(encoding='utf-8'))
        self.assertTrue(report['ok'])
        self.assertEqual(report['pillow_version'], expected_pillow)
        self.assertEqual(report['platform'], 'windows')
        self.assertEqual(set(report['assets']), {'ui.html', 'source-han-sans-cn.woff2', 'noto-serif-sc.woff2'})
        self.assertEqual(list(self.home.iterdir()), [self.report])

    def test_unfrozen_smoke_writes_failure_reason_and_nonzero_exit(self):
        proc = subprocess.run([sys.executable, '-B', str(ENTRY), '--smoke-report', str(self.report)],
                              env=dict(os.environ, PYTHONPATH=str(SRC)), timeout=10,
                              capture_output=True, text=True)
        self.assertEqual(proc.returncode, 1, proc.stderr)
        report = json.loads(self.report.read_text(encoding='utf-8'))
        self.assertFalse(report['ok'])
        self.assertRegex(report['error'], 'requires Windows 11 x64|Expected a frozen')

    def test_default_opens_settings_and_startup_errors_are_not_silent(self):
        with mock.patch.object(self.entry, '_require_windows'), mock.patch.object(self.entry, '_pillow_version'), \
                mock.patch.object(ui, 'serve', side_effect=[0, OSError('could not bind')]) as serve, \
                mock.patch.object(self.entry, '_notify') as notify:
            self.assertEqual(self.entry.main([]), 0)
            serve.assert_called_once_with(port=0)
            notify.assert_not_called()
            self.assertEqual(self.entry.main([]), 1)
            self.assertIn('could not bind', notify.call_args.args[0])
            self.assertTrue(notify.call_args.kwargs['error'])

    def test_scheduler_smoke_failure_is_noninteractive_and_does_not_publish_private_paths(self):
        from paperdrop.platforms import windows_scheduler

        with mock.patch.object(self.entry, '_require_windows'), \
                mock.patch.object(windows_scheduler, 'smoke', side_effect=OSError('private test identity or path')), \
                mock.patch.object(self.entry, '_notify') as notify:
            self.assertEqual(self.entry.main(['--schedule-smoke-report', str(self.report)]), 1)
            self.assertEqual(self.entry.main(['--schedule-smoke-report', 'relative.json']), 2)
            self.assertEqual(self.entry.main(['--schedule-smoke-report']), 2)
            notify.assert_not_called()
        payload = json.loads(self.report.read_text(encoding='utf-8'))
        self.assertEqual(set(payload), {'ok', 'registered', 'executed', 'pause_verified', 'resume_verified',
                                        'removed', 'error'})
        self.assertFalse(any(payload[key] for key in payload if key != 'error'))
        self.assertNotIn('private', payload['error'])

    def test_noninteractive_commands_do_not_open_settings_or_wallpaper_on_remove(self):
        from paperdrop.platforms import windows_runtime

        with mock.patch.object(self.entry, '_require_windows') as os_check, \
                mock.patch.object(self.entry, '_notify') as notify, mock.patch.object(ui, 'serve') as serve, \
                mock.patch.object(windows_runtime, 'remove_schedule', return_value=0) as remove, \
                mock.patch.object(windows_runtime, 'scheduled_run', return_value=1) as run:
            self.assertEqual(self.entry.main(['--remove-schedule']), 0)
            os_check.assert_called_once_with(smoke=True)
            remove.assert_called_once_with()
            run.assert_not_called()
            self.assertEqual(self.entry.main(['--scheduled-run', 'extra']), 2)
            self.assertEqual(self.entry.main(['--scheduled-run']), 1)
            self.assertEqual(os_check.call_args, mock.call(smoke=False))
            run.assert_called_once_with()
            notify.assert_not_called()
            serve.assert_not_called()