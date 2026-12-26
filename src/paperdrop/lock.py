"""Single-instance lock, so two schedules cannot fight over the wallpaper."""
from __future__ import annotations

import errno
import os
import pathlib

from .errors import BusyError
from .util import ensure_dir

if os.name == 'nt':
    import msvcrt
else:
    import fcntl


def _lock_windows(handle, crt, *, acquire):
    # A byte-range lock can extend beyond EOF. Both callers lock byte 0,
    # including when the file is newly created, without ever writing to it.
    handle.seek(0)
    try:
        crt.locking(handle.fileno(), crt.LK_NBLCK if acquire else crt.LK_UNLCK, 1)
    except OSError as error:
        # The Windows CRT reports a competing _LK_NBLCK as EACCES; opening
        # the file and seeking are outside this handler, so real I/O errors
        # from those operations cannot get mistaken for contention.
        if acquire and error.errno in (errno.EACCES, errno.EAGAIN):
            raise BusyError('Another PaperDrop run is already in progress.') from None
        raise


def _file_lock(handle, *, acquire):
    if os.name == 'nt':
        return _lock_windows(handle, msvcrt, acquire=acquire)
    if not acquire:
        return fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        raise BusyError('Another PaperDrop run is already in progress.') from None


class FileLock:
    def __init__(self, path):
        self.path = pathlib.Path(path)
        self._handle = None

    def acquire(self):
        if self._handle is not None:
            raise BusyError('Another PaperDrop run is already in progress.')
        ensure_dir(self.path.parent)
        handle = open(self.path, 'a+b')
        try:
            _file_lock(handle, acquire=True)
        except BaseException:
            handle.close()
            raise
        self._handle = handle
        return self

    def release(self):
        if self._handle is not None:
            try:
                _file_lock(self._handle, acquire=False)
            finally:
                self._handle.close()
                self._handle = None

    def __enter__(self):
        return self.acquire()

    def __exit__(self, exc_type, exc, tb):
        self.release()
        return False
