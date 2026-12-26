"""Manual Windows 11 wallpaper control through IDesktopWallpaper (Unicode COM)."""
from __future__ import annotations

import ctypes as ct
import os
from contextlib import contextmanager
from pathlib import Path
from uuid import UUID

from .base import Platform
from ..errors import PlatformError


# shobjidl_core.h. Use the interface's Unicode path methods instead of SPI's
# MAX_PATH-sized GET buffer or Windows' private TranscodedWallpaper files.
CLSID_DESKTOP_WALLPAPER = 'C2CF3110-460E-4FC1-B9D0-8A1C0C9CC4BD'
IID_DESKTOP_WALLPAPER = 'B92B56A9-8B55-4E14-9A89-0199BBB6F93B'
HRESULT = ct.c_int32
COINIT_APARTMENTTHREADED = 2
CLSCTX_LOCAL = 0x1 | 0x4  # CLSCTX_INPROC_SERVER | CLSCTX_LOCAL_SERVER
MANUAL_ONLY = 'PaperDrop Windows Preview does not support scheduling, watching, or self-upgrade.'


class _Guid(ct.Structure):
    _fields_ = [('data1', ct.c_uint32), ('data2', ct.c_uint16),
                ('data3', ct.c_uint16), ('data4', ct.c_ubyte * 8)]


def _check_hresult(value, call):
    if value < 0:
        raise PlatformError('%s failed (HRESULT 0x%08X).' % (call, value & 0xFFFFFFFF))


class DesktopWallpaper:
    """Native interface; create and release a COM object on the calling thread."""

    @staticmethod
    def _method(obj, slot, result, *args):
        vtable = ct.cast(obj, ct.POINTER(ct.POINTER(ct.c_void_p))).contents
        return ct.WINFUNCTYPE(result, ct.c_void_p, *args)(vtable[slot])

    @contextmanager
    def _desktop(self):
        ole = ct.WinDLL('ole32')
        ole.CoInitializeEx.argtypes = (ct.c_void_p, ct.c_uint32)
        ole.CoInitializeEx.restype = HRESULT
        ole.CoUninitialize.argtypes = ()
        ole.CoUninitialize.restype = None
        ole.CoCreateInstance.argtypes = (ct.POINTER(_Guid), ct.c_void_p, ct.c_uint32,
                                       ct.POINTER(_Guid), ct.POINTER(ct.c_void_p))
        ole.CoCreateInstance.restype = HRESULT
        ole.CoTaskMemFree.argtypes = (ct.c_void_p,)
        ole.CoTaskMemFree.restype = None
        _check_hresult(ole.CoInitializeEx(None, COINIT_APARTMENTTHREADED), 'CoInitializeEx')
        try:
            clsid = _Guid.from_buffer_copy(UUID(CLSID_DESKTOP_WALLPAPER).bytes_le)
            iid = _Guid.from_buffer_copy(UUID(IID_DESKTOP_WALLPAPER).bytes_le)
            obj = ct.c_void_p()
            _check_hresult(ole.CoCreateInstance(ct.byref(clsid), None, CLSCTX_LOCAL, ct.byref(iid),
                                                ct.byref(obj)), 'CoCreateInstance(IDesktopWallpaper)')
            if not obj:
                raise PlatformError('Windows did not return an IDesktopWallpaper interface.')
            try:
                yield obj, ole
            finally:
                self._method(obj, 2, ct.c_uint32)(obj)  # IUnknown::Release
        finally:
            ole.CoUninitialize()

    def set_wallpaper(self, path):
        with self._desktop() as (obj, _):
            call = self._method(obj, 3, HRESULT, ct.c_wchar_p, ct.c_wchar_p)
            # NULL monitor selects the user desktop; do not change its position/style.
            result = call(obj, None, path)
            _check_hresult(result, 'IDesktopWallpaper::SetWallpaper')
            if result != 0:
                raise PlatformError('Windows did not confirm the wallpaper request (HRESULT 0x%08X).'
                                    % result)

    def get_wallpaper(self):
        with self._desktop() as (obj, ole):
            call = self._method(obj, 4, HRESULT, ct.c_wchar_p, ct.POINTER(ct.c_void_p))
            path = ct.c_void_p()
            try:
                result = call(obj, None, ct.byref(path))
                _check_hresult(result, 'IDesktopWallpaper::GetWallpaper')
                # S_FALSE means mixed images or slideshow, not successful readback.
                return ct.wstring_at(path) if result == 0 and path else None
            finally:
                if path:
                    ole.CoTaskMemFree(path)


class Windows(Platform):
    name = 'windows'

    def __init__(self, config=None, desktop=None):
        super().__init__(config=config)
        self.desktop = desktop if desktop is not None else DesktopWallpaper()

    def apply(self, image_path):
        path = Path(image_path).resolve(strict=True)
        if not path.is_file():
            raise PlatformError('Wallpaper must be a local image file: %s' % path)
        if path.suffix.lower() not in {'.jpg', '.jpeg', '.png', '.bmp'}:
            raise PlatformError('Windows Preview accepts JPEG, PNG or BMP wallpaper images.')
        self.desktop.set_wallpaper(str(path))
        return ['Windows desktop']

    def current(self):
        return self.desktop.get_wallpaper() or None

    def wallpaper_paths_match(self, current, expected):
        # Compare file identity, not strings: Windows may return a path with
        # different case, short components or an extended path prefix. Neither
        # another filename with identical bytes nor missing paths prove a match.
        if not Path(current).is_absolute():
            return False
        try:
            return os.path.samefile(current, expected)
        except OSError:
            return False

    def status_lines(self):
        return [MANUAL_ONLY]