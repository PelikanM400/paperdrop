"""Default locations. Everything is user-scoped; nothing writes to system paths."""
from __future__ import annotations

import os
import pathlib
from dataclasses import dataclass

from .errors import ConfigError
from .util import expand_path

APP_DIR = 'paperdrop'


def home_dir():
    """Base home for PaperDrop defaults; PAPERDROP_HOME makes that testable."""
    override = os.environ.get('PAPERDROP_HOME')
    if override:
        return pathlib.Path(os.path.expanduser(override))
    return pathlib.Path(os.path.expanduser('~'))


def default_config_file():
    from .config import ENV_CONFIG
    override = os.environ.get(ENV_CONFIG)
    if override:
        if os.name == 'nt':
            return _absolute_user_path(override, windows_app_dir())
        return pathlib.Path(os.path.expanduser(override))
    if os.name == 'nt':
        return windows_app_dir() / 'config.json'
    return home_dir() / '.config' / APP_DIR / 'config.json'


def windows_app_dir():
    """Use per-user LocalAppData, never the install, current or temp directory."""
    if os.environ.get('PAPERDROP_HOME'):
        base = expand_path(os.environ['PAPERDROP_HOME'])
        if not base.is_absolute():
            raise ConfigError('PAPERDROP_HOME must be absolute on Windows.')
    else:
        local = os.environ.get('LOCALAPPDATA')
        base = pathlib.Path(local) if local else home_dir() / 'AppData' / 'Local'
        if not base.is_absolute():
            base = home_dir() / 'AppData' / 'Local'
        if not base.is_absolute():
            raise ConfigError('Could not find a per-user LocalAppData path.')
    return base / 'PaperDrop'


def _absolute_user_path(value, base):
    path = expand_path(value)
    if path.is_absolute():
        return path
    if path.anchor:
        raise ConfigError('Ambiguous Windows path; use a full path or plain relative path: %s' % path)
    return base / path


@dataclass(frozen=True)
class Paths:
    config_file: pathlib.Path
    cache_dir: pathlib.Path
    state_file: pathlib.Path
    log_file: pathlib.Path
    lock_file: pathlib.Path

    @classmethod
    def from_config(cls, config, config_file=None):
        if config_file is not None:
            config_file = pathlib.Path(config_file)
        else:
            config_file = default_config_file()
        if os.name == 'nt':
            config_file = _absolute_user_path(config_file, windows_app_dir())
            cache_dir = _absolute_user_path(config['cache_dir'], config_file.parent)
            state_file = _absolute_user_path(config['state_file'], config_file.parent)
            log_file = _absolute_user_path(config['log']['path'], config_file.parent)
        else:
            cache_dir = expand_path(config['cache_dir'])
            state_file = expand_path(config['state_file'])
            log_file = expand_path(config['log']['path'])
        lock_file = state_file.parent / (APP_DIR + '.lock')
        return cls(config_file=config_file, cache_dir=cache_dir, state_file=state_file,
                   log_file=log_file, lock_file=lock_file)
