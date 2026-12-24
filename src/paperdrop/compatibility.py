"""Fail-closed runtime checks for security-sensitive image decoding."""
from __future__ import annotations

from importlib import import_module
import re


MIN_PYTHON = (3, 11)
MIN_PILLOW = (13, 0, 0)
_PILLOW_VERSION = re.compile(r'([0-9]+)\.([0-9]+)\.([0-9]+)\Z', re.ASCII)


def pillow_version_tuple(value):
    """Parse the numeric release portion; reject unknown version spellings."""
    if not isinstance(value, str):
        return None
    match = _PILLOW_VERSION.fullmatch(value)
    if match is None:
        return None
    return tuple(int(part) for part in match.groups())


def installed_pillow_version():
    """Return the version of the PIL package that image code will actually import."""
    try:
        pillow = import_module('PIL')
    except ImportError:
        return None
    version = getattr(pillow, '__version__', None)
    return version if isinstance(version, str) else None


def runtime_issue(python_version, pillow_version):
    """Return a user-safe reason to stop, or None when requirements are met."""
    try:
        python_pair = tuple(int(part) for part in python_version[:2])
    except (TypeError, ValueError, IndexError):
        return 'Unable to verify the Python version; PaperDrop stopped for safety.'
    if python_pair < MIN_PYTHON:
        return ('PaperDrop requires Python 3.11 or newer for secure image handling. '
                'This installation is using Python %s.%s. Upgrade Python and reinstall PaperDrop; '
                'your configuration and schedule are unchanged.' % python_pair)

    parsed = pillow_version_tuple(pillow_version)
    if parsed is None or parsed < MIN_PILLOW:
        installed = pillow_version if isinstance(pillow_version, str) else 'not installed'
        return ('PaperDrop requires Pillow 13.0.0 or newer for secure image handling; '
                'this installation has %s. The automatic upgrader preserves existing Pillow, '
                'so reinstall PaperDrop with pipx using the official release instructions. '
                'Your configuration and schedule are unchanged.' % installed)
    return None