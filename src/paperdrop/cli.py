"""Command line interface.

User-facing commands: run, update, status, install, uninstall, pause, resume,
doctor — plus apply-cached and watch, which the desktop schedule uses.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import pathlib
import subprocess
import sys
import threading

from . import __version__
from .compatibility import installed_pillow_version, pillow_version_tuple, runtime_issue
from .config import ENV_CONFIG, ConfigError, example_config, load_config, validate
from .errors import BusyError, PaperDropError
from .journal import build_logger
from .lock import FileLock
from .paths import Paths
from .pipeline import apply_cached, run_once, screen_poll_loop, screen_poll_seconds
from .platforms import detect_platform
from .state import State
from .cache import Cache

LOG = logging.getLogger('paperdrop')

EPILOG = ("PaperDrop ships no images and publishes nothing. Configure a public manifest "
          "or image URL; see the README for details.")


def build_parser():
    windows = sys.platform == 'win32'
    description = ('Windows Preview: manual wallpaper changes only.' if windows else
                   'Daily wallpaper client for macOS and Linux (Xfce).')
    parser = argparse.ArgumentParser(prog='paperdrop', description=description, epilog=EPILOG)
    parser.add_argument('--version', action='version', version='paperdrop ' + __version__)
    parser.add_argument('--config', metavar='PATH',
                        help='config file (default: %s, or $%s)' %
                             (r'%%LOCALAPPDATA%%\PaperDrop\config.json' if windows else
                              '~/.config/paperdrop/config.json', ENV_CONFIG))
    parser.add_argument('--verbose', action='store_true', help='more detail in the log')
    parser.add_argument('--json', action='store_true', help='machine-readable output')
    parser.add_argument('--print-example-config', action='store_true',
                        help='print a commented example config and exit')
    sub = parser.add_subparsers(dest='command')

    run = sub.add_parser('run', help="fetch and apply today's wallpaper")
    run.add_argument('--force', action='store_true', help='ignore the same-day check')
    run.add_argument('--check', action='store_true',
                     help="cheap run: repair the desktop from the cache when today's source is "
                          'known; never downloads, and reports a stale or undated source instead')

    update = sub.add_parser('update', help='replace the wallpaper now (same as "run --force")')
    update.set_defaults(force=True)

    upgrade = sub.add_parser('upgrade', help='upgrade PaperDrop itself, then open settings')
    upgrade.add_argument('--no-ui', action='store_true', help='upgrade without opening settings')

    sub.add_parser('status', help='show config, cache and desktop state')
    install = sub.add_parser('install', help='configure the daily schedule, then open settings')
    install.add_argument('--no-ui', action='store_true', help='install the schedule without opening settings')
    uninstall = sub.add_parser('uninstall', help='remove the schedule (keeps the cache)')
    uninstall.add_argument('--purge', action='store_true', help='also delete the cached images')
    sub.add_parser('pause', help='stop the schedule without removing it')
    sub.add_parser('resume', help='restart a paused schedule')
    sub.add_parser('doctor', help='check this machine for the prerequisites')
    sub.add_parser('apply-cached', help='re-apply the cached image (no network)')
    sub.add_parser('watch', help='apply the cached image, then re-apply when screens change')
    ui = sub.add_parser('ui', help='open a local settings page in your browser')
    ui.add_argument('--port', type=int, default=8765, metavar='PORT',
                    help='loopback port to listen on (default: 8765)')
    ui.add_argument('--no-open', action='store_true', help='do not launch a browser')
    # Accept --json/--verbose after the subcommand as well as before it.
    for child in sub.choices.values():
        child.add_argument('--json', action='store_true', default=argparse.SUPPRESS,
                           help=argparse.SUPPRESS)
        child.add_argument('--verbose', action='store_true', default=argparse.SUPPRESS,
                           help=argparse.SUPPRESS)
    return parser


def _load(args) -> tuple:
    """Return ``(config, config_file)``; raise ConfigError when it cannot be read."""
    return load_config(args.config)


def _load_or_defaults(args) -> tuple:
    """``(config, config_file, error)`` for diagnostics that must still run.

    Falls back to the example config when the real file cannot be read, and says
    why. Never hand `_load`'s second element around as if it were an error: on
    success it is the *path*, and reading it as a failure made `doctor` report a
    perfectly good config as FAIL and exit 1, which broke any `&&` chain
    containing it (the documented upgrade path did exactly that).
    """
    config_file = args.config or paths_default()
    try:
        config, path = load_config(args.config)
        return config, path, None
    except ConfigError as error:
        return validate(example_config()), config_file, str(error)


def _print(message):
    print(message)


def _json(payload):
    print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))


def _auto_ui_allowed(args):
    """Automatic popups are for interactive desktop use, never jobs or SSH."""
    if getattr(args, 'no_ui', False) or args.json:
        return False
    if any(os.environ.get(key) for key in ('SSH_CONNECTION', 'SSH_CLIENT', 'SSH_TTY', 'CI')):
        return False
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        return False
    return sys.platform == 'darwin' or (sys.platform.startswith('linux') and
                                      bool(os.environ.get('DISPLAY') or os.environ.get('WAYLAND_DISPLAY')))


def _upgrade(args):
    from .upgrade import UpgradeError, upgrade_software
    try:
        result = upgrade_software()
    except UpgradeError as error:
        if args.json:
            _json({'ok': False, 'error': str(error)})
        else:
            print('paperdrop: %s' % error, file=sys.stderr)
        return 1
    if args.json:
        _json(result)
    else:
        _print(('upgraded to PaperDrop %s' if result['changed'] else
                'PaperDrop %s is already up to date') % result['version'])
    if result['changed'] and not args.no_ui and not args.json and _auto_ui_allowed(args):
        command = [result['python'], '-I', '-m', 'paperdrop']
        if args.config:
            command += ['--config', args.config]
        command += ['ui']
        try:
            return subprocess.call(command)
        except OSError:
            print('paperdrop: upgraded, but settings could not start; run "paperdrop ui".', file=sys.stderr)
            return 1
    return 0


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.print_example_config:
        print(json.dumps(example_config(), ensure_ascii=False, indent=2))
        return 0

    command = args.command or 'status'
    if args.command is None:
        parser.print_help()
        return 0

    if sys.platform == 'win32' and command in {
            'install', 'uninstall', 'pause', 'resume', 'watch', 'upgrade', 'apply-cached'}:
        from .platforms.windows import MANUAL_ONLY
        message = '%s is unavailable in the Windows Preview. %s' % (command, MANUAL_ONLY)
        if args.json:
            _json({'ok': False, 'error': message})
        else:
            print('paperdrop: ' + message, file=sys.stderr)
        return 1

    # Keep diagnosis and non-image maintenance usable on older environments.
    # Commands that fetch, inspect or apply images fail closed; `upgrade` has its
    # own pre-network check so users get the reinstall instruction.
    if command not in {'doctor', 'status', 'pause', 'resume', 'uninstall', 'upgrade'}:
        issue = runtime_issue(sys.version_info, installed_pillow_version())
        if issue:
            print('paperdrop: ' + issue, file=sys.stderr)
            return 1

    build_logger(None, console=True, verbose=args.verbose)  # until we know the log path

    if command == 'upgrade':
        return _upgrade(args)

    if command == 'ui':
        from .ui import serve
        return serve(args.config, port=getattr(args, 'port', 8765),
                     open_browser=not getattr(args, 'no_open', False))

    if command == 'doctor':
        return _doctor(args)

    install_ui = (command == 'install' and not args.no_ui and not args.json
                  and _auto_ui_allowed(args))
    if install_ui:
        from .paths import default_config_file
        target = pathlib.Path(args.config) if args.config else default_config_file()
        if not os.path.lexists(target.expanduser()):
            from .ui import serve
            return serve(args.config)

    try:
        config, config_path = _load(args)
    except ConfigError as error:
        print('paperdrop: %s' % error, file=sys.stderr)
        return 2

    paths = Paths.from_config(config, config_file=config_path)
    build_logger(paths.log_file, max_bytes=config['log']['max_bytes'], keep=config['log']['keep'],
                 verbose=args.verbose, console=args.verbose)
    LOG.debug('config loaded from %s', config_path)

    try:
        if command in ('run', 'update'):
            return _run(args, config, paths)
        if command == 'status':
            return _status(args, config, paths)
        if command == 'install':
            result = _install(args, config, paths)
            if result == 0 and install_ui:
                from .ui import serve
                return serve(str(config_path))
            return result
        if command == 'uninstall':
            return _uninstall(args, config, paths, purge=getattr(args, 'purge', False))
        if command in ('pause', 'resume'):
            return _toggle(args, config, paths, command)
        if command == 'apply-cached':
            return _apply_cached(args, config, paths)
        if command == 'watch':
            return _watch(args, config, paths)
    except PaperDropError as error:
        print('paperdrop: %s' % error, file=sys.stderr)
        return 1

    parser.print_help()
    return 0


def _platform(config):
    platform = detect_platform(config)
    # Every entry point keeps the log budget honest. On macOS this shrinks the
    # two files launchd writes for us, which it never rotates itself; without it
    # a bug that spams output could fill the disk. Costs one stat per file.
    for path, before in platform.cap_own_logs(config['log']['max_bytes']):
        LOG.info('shrank %s (was %d bytes) to stay within the log cap', path, before)
    return platform


def _run(args, config, paths):
    force = bool(getattr(args, 'force', False))
    check_only = bool(getattr(args, 'check', False))
    lock = FileLock(paths.lock_file)
    try:
        lock.acquire()
    except BusyError as error:
        LOG.info('%s', error)
        if args.json:
            _json({'outcome': 'busy', 'detail': str(error)})
        else:
            _print('another PaperDrop run is in progress; nothing to do')
        return 1 if sys.platform == 'win32' else 0
    try:
        platform = _platform(config)
        result = run_once(config, paths, platform, force=force, check_only=check_only, logger=LOG)
    except PaperDropError as error:
        LOG.error('%s', error)
        if args.json:
            _json({'outcome': 'failed', 'detail': str(error)})
        else:
            _print('failed: %s' % error)
        return 1
    finally:
        lock.release()
    if args.json:
        _json(result.to_dict())
    else:
        _print('%s: %s' % (result.outcome, result.detail))
        for warning in result.warnings:
            _print('note: %s' % warning)
    return result.exit_code


def _status(args, config, paths):
    platform = _platform(config)
    state = State(paths.state_file).load()
    cache = Cache(paths.cache_dir)
    current, previous = cache.current(), cache.previous()
    payload = {
        'version': __version__,
        'config_file': str(paths.config_file),
        'source': {'mode': config['source']['mode'], 'url': config['source']['url']},
        'manifest_consistency': ('sha256 verified' if config['source']['mode'] == 'manifest'
                                 else 'NONE (image mode: weak guarantee)'),
        'cache_dir': str(paths.cache_dir),
        'current_image': str(current) if current else None,
        'previous_image': str(previous) if previous else None,
        'state_file': str(paths.state_file),
        'last_success': state.last_success,
        'last_attempt': state.last_attempt,
        'platform': platform.name,
        'desktop': platform.status_lines(),
        'scheduler': ({'supported': False} if sys.platform == 'win32' else
                      {'daily_time': config['schedule']['daily_time']}),
    }
    if args.json:
        _json(payload)
        return 0
    _print('paperdrop %s' % __version__)
    _print('config:     %s' % paths.config_file)
    _print('source:     %s (%s)' % (config['source']['url'], config['source']['mode']))
    if config['source']['mode'] == 'image':
        _print('            WEAK GUARANTEE: image mode has no manifest consistency check')
    _print('cache dir:  %s' % paths.cache_dir)
    _print('current:    %s' % (current or 'none yet'))
    _print('previous:   %s' % (previous or 'none yet'))
    success = state.last_success
    if success:
        _print('last ok:    %s (%s)' % (success.get('finished_at'), success.get('local_date')))
        _print('            image %s' % success.get('image_sha256'))
        recorded_source = success.get('source_url')
        if recorded_source:
            note = ('' if recorded_source == config['source']['url'].strip()
                    else '   (the configured source has changed since then)')
            _print('            source %s%s' % (recorded_source, note))
    else:
        _print('last ok:    never')
    attempt = state.last_attempt
    if attempt and not attempt.get('ok'):
        _print('last try:   FAILED %s (%s)' % (attempt.get('reason'), attempt.get('finished_at')))
    elif attempt and attempt.get('outcome') == 'unchanged':
        _print('last check: %s (nothing to do: already up to date)'
               % attempt.get('finished_at'))
    for line in payload['desktop']:
        _print(line)
    return 0


def _install(args, config, paths):
    platform = _platform(config)
    created = platform.install(paths, config['schedule']['daily_time'])
    if args.json:
        _json({'installed': created, 'daily_time': config['schedule']['daily_time'],
               'platform': platform.name})
        return 0
    _print('installed the daily schedule (%s, %s):' % (config['schedule']['daily_time'],
                                                       platform.name))
    for path in created:
        _print('  %s' % path)
    _print('run "paperdrop status" to confirm, or "paperdrop run" for an immediate update.')
    return 0


def _uninstall(args, config, paths, purge=False):
    platform = _platform(config)
    removed = platform.uninstall(purge=purge)
    wiped = []
    if purge:
        wiped = Cache(paths.cache_dir).clear()
    if args.json:
        _json({'removed': removed, 'purged': wiped})
        return 0
    for path in removed:
        _print('removed %s' % path)
    if purge:
        _print('deleted %d cached file(s)' % len(wiped))
    else:
        _print('the cached wallpaper was kept (%s). Use "uninstall --purge" to delete it.' %
               paths.cache_dir)
    return 0


def _toggle(args, config, paths, command):
    platform = _platform(config)
    message = platform.pause() if command == 'pause' else platform.resume()
    if args.json:
        _json({'command': command, 'result': message})
        return 0
    _print(message)
    return 0


def _apply_cached(args, config, paths):
    platform = _platform(config)
    path = apply_cached(config, paths, platform, logger=LOG)
    if args.json:
        _json({'applied': str(path)})
        return 0
    _print('applied %s' % path)
    return 0


def _watch(args, config, paths):
    """Resident helper: apply the cache now, then keep every screen up to date."""
    platform = _platform(config)
    if not platform.supports_screen_watch:
        print('paperdrop: this platform does not support screen watching yet.', file=sys.stderr)
        return 1
    # Both agents start at login, so an updater can hold the lock at this instant.
    # A busy lock must not end the resident process: the helper resolves and applies
    # the active image inside the same lock on its first event anyway, whereas
    # exiting here makes launchd record a failure and relaunch on a ten-second
    # throttle — leaving screen-change and wake protection off during that gap.
    try:
        apply_cached(config, paths, platform, logger=LOG)
    except BusyError as error:
        LOG.info('an updater is already running; the resident helper applies the active '
                 'image itself: %s', error)
    interval = screen_poll_seconds(config)
    if interval <= 0:
        LOG.info('watching for screen configuration changes')
        return platform.watch(str(paths.cache_dir), lock_file=paths.lock_file)
    # The helper's own notifications are not enough: macOS never delivered the
    # screen-parameter notification to the headless helper (only wake events
    # arrived), so a display reconnected after a run kept the wallpaper it
    # remembered. Run the helper for the events it does receive in *this* thread —
    # its exit code is what launchd sees, so a helper that dies is still reported —
    # and poll the desktop for every screen beside it.
    threading.Thread(target=screen_poll_loop, args=(config, paths, platform),
                     kwargs={'logger': LOG, 'interval': interval}, daemon=True,
                     name='paperdrop-screen-poll').start()
    LOG.info('watching for screen configuration changes (native events plus a poll '
             'every %ds)', interval)
    return platform.watch(str(paths.cache_dir), lock_file=paths.lock_file)


def _doctor(args):
    config, config_file, config_error = _load_or_defaults(args)
    paths = Paths.from_config(config, config_file=config_file)
    rows = []
    rows.append(('configuration', config_error is None,
                 str(config_file) if config_error is None else config_error))
    rows.append(('python', tuple(sys.version_info[:2]) >= (3, 11),
                 '%s (requires >=3.11)' % sys.version.split()[0]))
    pillow_version = installed_pillow_version()
    pillow_tuple = pillow_version_tuple(pillow_version)
    rows.append(('Pillow (image verification)',
                 pillow_tuple is not None and pillow_tuple >= (13, 0, 0),
                 ('Pillow %s (requires >=13.0.0)' % pillow_version)
                 if pillow_version else 'not installed (requires Pillow >=13.0.0)'))
    try:
        platform = detect_platform(config)
        rows.append(('desktop platform', True, platform.name))
        rows.extend(platform.doctor())
    except PaperDropError as error:
        rows.append(('desktop platform', False, str(error)))
    try:
        Cache(paths.cache_dir).ensure()
        probe = paths.cache_dir / '.write-probe'
        probe.write_text('ok', encoding='utf-8')
        probe.unlink()
        rows.append(('cache directory writable', True, str(paths.cache_dir)))
    except OSError as error:
        rows.append(('cache directory writable', False, '%s (%s)' % (paths.cache_dir, error)))
    try:
        FileLock(paths.lock_file).acquire().release()
        rows.append(('state directory writable', True, str(paths.lock_file.parent)))
    except (OSError, PaperDropError) as error:
        rows.append(('state directory writable', False, str(error)))
    if args.json:
        _json([{'check': name, 'ok': ok, 'detail': detail} for name, ok, detail in rows])
    else:
        for name, ok, detail in rows:
            _print('%-32s %s  %s' % (name, 'ok  ' if ok else 'FAIL', detail))
        _print('\nPaperDrop never needs a token, and never clones or publishes a wallpaper '
               'repository.')
    return 0 if all(ok for _, ok, _ in rows) else 1


def paths_default():
    from .paths import default_config_file
    return default_config_file()
