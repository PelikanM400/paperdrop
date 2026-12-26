"""Windows bundle runtime: common manual/scheduled pipeline and diagnostics."""
from __future__ import annotations

import datetime as dt
import logging
import sys

from ..config import load_config
from ..errors import BusyError, PaperDropError
from ..lock import FileLock
from ..paths import Paths
from ..util import atomic_write, read_json
from . import windows_scheduler as scheduler


def run_wallpaper(config_path, *, manual=False, confirmed_source=None, now=None):
    from ..compatibility import installed_pillow_version, runtime_issue
    from ..journal import build_logger
    from ..pipeline import run_once
    from ..platforms import detect_platform

    issue = runtime_issue(sys.version_info, installed_pillow_version())
    if issue:
        raise PaperDropError(issue)
    config, resolved = load_config(config_path)
    if manual and config['source']['url'] != confirmed_source:
        raise PaperDropError('已保存的图源已变化，请刷新设置并重新确认。')
    if config['source']['mode'] != 'manifest':
        raise PaperDropError('Windows 设置仅支持经过 SHA-256 校验的清单图源。')
    paths = Paths.from_config(config, config_file=resolved)
    with FileLock(paths.lock_file):
        logger = build_logger(paths.log_file, max_bytes=config['log']['max_bytes'],
                              keep=config['log']['keep'], console=False,
                              logger=logging.Logger('paperdrop.windows'))
        try:
            if not logger.handlers:
                logger.addHandler(logging.NullHandler())  # no logging.lastResort handler in the windowed EXE
            result = run_once(config, paths, detect_platform(config), force=manual, logger=logger, now=now)
            ok = result.ok and (result.applied or not manual)
            logger.log(logging.INFO if ok else logging.ERROR, '%s %s: %s',
                       'manual' if manual else 'scheduled', result.outcome, result.detail)
            return result
        finally:
            for handler in logger.handlers:
                handler.close()


def _diagnostic_file(operation):
    return scheduler.local_app_dir() / ('schedule-' + operation + '-last.json')


def last_diagnostic():
    try:
        return read_json(_diagnostic_file('run'))
    except (OSError, PaperDropError):
        return None


def record_diagnostic(operation, outcome, detail):
    import json

    payload = {'outcome': outcome, 'detail': str(detail)[:800],
               'time': dt.datetime.now().astimezone().isoformat(timespec='seconds')}
    try:
        atomic_write(_diagnostic_file(operation),
                     (json.dumps(payload, ensure_ascii=False) + '\n').encode('utf-8'), 0o600)
    except (OSError, PaperDropError) as error:
        if sys.stderr is not None:
            print('PaperDrop: cannot save scheduler diagnostics: %s' % error, file=sys.stderr)
        return False  # Task Scheduler's LastTaskResult still carries the exit code.
    return True


def scheduled_run(*, now=None):
    try:
        scheduler.interactive_session()
        status = scheduler.production_scheduler().status()
        # Re-read the actual task even if a trigger raced a pause/remove. Do not
        # trust scheduled command-line timing, environment, or portable defaults.
        now = now or dt.datetime.now().astimezone()
        if status['kind'] != 'enabled':
            outcome, detail, code = 'skipped', 'No enabled PaperDrop task.', 0
        elif not scheduler.due(now, status['daily_time']):
            outcome, detail, code = 'skipped', 'Before today’s local scheduled time.', 0
        else:
            result = run_wallpaper(scheduler.installed_config(), now=now)
            outcome, detail, code = result.outcome, result.detail, 0 if result.ok else 1
    except BusyError:
        outcome, detail, code = 'skipped', 'Another PaperDrop run already holds the update lock.', 0
    except Exception as error:
        outcome, detail, code = 'failed', '%s: %s' % (type(error).__name__, error), 1
    if not record_diagnostic('run', outcome, detail) and code == 0:
        return 3
    return code


def remove_schedule():
    try:
        # Does not consult or modify config. Inno calls while the executable is
        # still present. The task must match this user and exact executable path.
        with scheduler.schedule_lock():
            scheduler.production_scheduler(installed=False).remove()
    except Exception as error:
        record_diagnostic('remove', 'failed', '%s: %s' % (type(error).__name__, error))
        if sys.stderr is not None:
            print('PaperDrop: schedule removal failed: %s' % error, file=sys.stderr)
        return 1
    return 0
