"""Interruptible file notifications for Windows 7+, with caller-owned fallback.

The directory stays open across atomic file replacements. Only one read is
outstanding per handle. An overflow wakes every consumer for reconciliation.
"""
import asyncio
import os
import struct
import threading


def subscribe(directory, notify, *, filename=None, recursive=False):
    """Run notify on the reader thread. None requests portable polling."""
    if os.name != 'nt':
        return None
    try:
        return _Subscription(directory, notify, filename, recursive)
    except (OSError, RuntimeError):
        return None


class _Subscription:
    def __init__(self, directory, notify, filename, recursive):
        from . import win_directory as win
        self._notify = notify
        self._name = os.path.normcase(os.path.basename(filename)) if filename else None
        self._recursive = recursive
        self._lock = threading.Lock()
        self._closed = False
        self.failed = False
        self._thread = threading.Thread(target=self._run, name='dsh-directory-watch', daemon=True)
        self._read = win.DirectoryRead(directory)
        try:
            self._read.start(recursive)
            self._thread.start()
        except BaseException:
            self._read.close()
            raise

    def _matches(self, data):
        if not data or self._name is None:
            return True
        offset = 0
        while True:
            step, _, size = struct.unpack_from('<III', data, offset)
            raw = data[offset + 12:offset + 12 + size]
            if os.path.normcase(raw.decode('utf-16-le', 'surrogatepass')) == self._name:
                return True
            if not step:
                return False
            offset += step

    def _run(self):
        try:
            while True:
                data = self._read.finish()
                with self._lock:
                    if self._closed:
                        return
                    self._read.start(self._recursive)
                if self._matches(data):
                    self._notify()
        except (OSError, ValueError, struct.error, RuntimeError):
            if not self._closed:
                self.failed = True
                self._notify()

    def close(self):
        with self._lock:
            if self._closed:
                return
            self._closed = True
            self._read.cancel()
        self._thread.join()
        self._read.close()


class DirectoryWake:
    """Coalesce notifications and make both polling and debounce interruptible."""
    def __init__(self, directory, *, filename=None, recursive=False):
        loop = asyncio.get_running_loop()
        self.event = asyncio.Event()
        self.subscription = subscribe(directory, lambda: loop.call_soon_threadsafe(self.event.set),
                                      filename=filename, recursive=recursive)

    async def wait(self, fallback):
        if self.subscription and self.subscription.failed:
            self.close()
        if self.subscription:
            await self.event.wait()
        else:
            try:
                await asyncio.wait_for(self.event.wait(), fallback)
            except asyncio.TimeoutError:
                pass
        self.event.clear()

    def close(self):
        if self.subscription:
            self.subscription.close()
            self.subscription = None
        self.event.set()
