"""Win32 overlapped directory read, loaded only on Windows."""
import ctypes as c
from ctypes.wintypes import BOOL, DWORD, HANDLE, LPCWSTR, LPVOID


class _Overlapped(c.Structure):
    _fields_ = [('Internal', c.c_size_t), ('InternalHigh', c.c_size_t),
                ('Offset', DWORD), ('OffsetHigh', DWORD), ('hEvent', HANDLE)]


_kernel = c.WinDLL('kernel32', use_last_error=True)
_kernel.CreateFileW.argtypes = [LPCWSTR, DWORD, DWORD, LPVOID, DWORD, DWORD, HANDLE]
_kernel.CreateFileW.restype = HANDLE
_kernel.ReadDirectoryChangesW.argtypes = [HANDLE, LPVOID, DWORD, BOOL, DWORD, LPVOID,
                                          c.POINTER(_Overlapped), LPVOID]
_kernel.GetOverlappedResult.argtypes = [HANDLE, c.POINTER(_Overlapped), c.POINTER(DWORD), BOOL]
_kernel.CancelIoEx.argtypes = [HANDLE, c.POINTER(_Overlapped)]
_kernel.CloseHandle.argtypes = [HANDLE]

_FILE_LIST_DIRECTORY = 1
_SHARE_READ_WRITE_DELETE = 7
_OPEN_EXISTING = 3
_BACKUP_SEMANTICS_OVERLAPPED = 0x02000000 | 0x40000000
# File and directory names, attributes, size, last write and security.
_CHANGES = 1 | 2 | 4 | 8 | 16 | 256


class DirectoryRead:
    def __init__(self, directory):
        self.buffer = c.create_string_buffer(16384)
        self.pending = False
        self.handle = _kernel.CreateFileW(str(directory), _FILE_LIST_DIRECTORY,
                                          _SHARE_READ_WRITE_DELETE, None, _OPEN_EXISTING,
                                          _BACKUP_SEMANTICS_OVERLAPPED, None)
        if self.handle == HANDLE(-1).value:
            raise c.WinError(c.get_last_error())

    def start(self, recursive):
        self.request = _Overlapped()
        if not _kernel.ReadDirectoryChangesW(self.handle, self.buffer, len(self.buffer),
                                              recursive, _CHANGES, None, c.byref(self.request), None):
            raise c.WinError(c.get_last_error())
        self.pending = True

    def finish(self):
        size = DWORD()
        ok = _kernel.GetOverlappedResult(self.handle, c.byref(self.request), c.byref(size), True)
        self.pending = False
        if not ok:
            raise c.WinError(c.get_last_error())
        return self.buffer[:size.value]

    def cancel(self):
        if self.pending:
            _kernel.CancelIoEx(self.handle, c.byref(self.request))

    def close(self):
        # CancelIoEx merely requests cancellation. Keep the buffer and request
        # alive until completion even if the reader thread never started.
        if self.pending:
            self.cancel()
            try:
                self.finish()
            except OSError:
                pass
        _kernel.CloseHandle(self.handle)
