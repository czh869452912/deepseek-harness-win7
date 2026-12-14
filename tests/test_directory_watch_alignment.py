"""Native idle cost, exact-path changes, failure fallback and teardown."""
import asyncio
import os
import threading
import time

import pytest

from dsh.cordis import Context
from dsh.credentials.local_current import CurrentCredentialsLocalPlugin
from dsh.util import directory_watch


@pytest.mark.asyncio
@pytest.mark.parametrize('native', [False, pytest.param(True, marks=pytest.mark.skipif(
    os.name != 'nt', reason='requires Win32 directory notifications'))])
async def test_credential_idle_replace_and_dispose(tmp_path, monkeypatch, native):
    if not native:
        monkeypatch.setattr(directory_watch, 'subscribe', lambda *a, **kw: None)
    path = tmp_path / 'credentials.yaml'
    path.write_text('version: 1\nrefs: {DEMO: abc}\n', encoding='utf-8')
    path.chmod(0o600)
    ctx = Context()
    updates = asyncio.Queue()
    ctx.on('credentials/reference-updated', updates.put_nowait)
    await ctx.plugin(CurrentCredentialsLocalPlugin, dict(path=str(path)))
    service = ctx.credentials
    try:
        await asyncio.sleep(.15)
        watcher = service._wake.subscription
        assert bool(watcher) == native
        reads = []
        read = service._read

        def counted():
            reads.append(time.perf_counter())
            return read()

        monkeypatch.setattr(service, '_read', counted)
        (tmp_path / 'sibling').write_text('ignored', encoding='utf-8')
        await asyncio.sleep(.8)
        assert len(reads) <= (0 if native else 2)
        stamp = path.stat()
        temp = tmp_path / 'replacement'
        temp.write_text('version: 1\nrefs: {DEMO: xyz}\n', encoding='utf-8')
        temp.chmod(0o600)
        os.utime(temp, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
        temp.replace(path)
        assert await asyncio.wait_for(updates.get(), 1.8) == 'DEMO'
        assert service.resolve('DEMO').value == 'xyz'
        path.unlink()
        assert await asyncio.wait_for(updates.get(), 1.8) == 'DEMO'
        assert service.resolve('DEMO') is None
    finally:
        await ctx.fiber.dispose()
    assert service._watcher.done()
    if native:
        assert not watcher._thread.is_alive()


@pytest.mark.skipif(os.name != 'nt', reason='requires Win32 directory notifications')
def test_native_watch_recursive_and_cancel(tmp_path):
    directory = tmp_path / 'nested'
    directory.mkdir()
    changed = threading.Event()
    for index in range(12):
        watcher = directory_watch.subscribe(tmp_path, changed.set, recursive=True)
        assert watcher
        try:
            if index == 0:
                (directory / 'file').write_text('value', encoding='utf-8')
                assert changed.wait(2) and not watcher.failed
        finally:
            watcher.close()
            watcher.close()
        assert not watcher._thread.is_alive()


@pytest.mark.asyncio
async def test_failed_notification_source_wakes_and_releases(monkeypatch, tmp_path):
    closed = []

    class Watcher:
        failed = False
        def close(self):
            closed.append(self)

    def subscribe(directory, notify, **options):
        watcher = Watcher()
        watcher.failed = True
        notify()
        return watcher

    monkeypatch.setattr(directory_watch, 'subscribe', subscribe)
    watch = directory_watch.DirectoryWake(tmp_path)
    await asyncio.wait_for(watch.wait(.5), 1)
    assert len(closed) == 1 and watch.subscription is None
    watch.close()
    assert len(closed) == 1
