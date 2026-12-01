import asyncio
import builtins
import os

import pytest

from dsh.cordis import Context
from dsh.cordis import hmr
from scripts.rc022_hmr_watch_probe import observe


@pytest.mark.asyncio
async def test_idle_config_audit_detects_rewrite_with_same_stamp(tmp_path, monkeypatch):
    path = tmp_path / 'settings.yml'
    path.write_text('value: 1\n', encoding='utf-8')
    stamp = path.stat()
    reads = []
    changes = asyncio.Queue()

    def tracked_open(filename, *args, **kwargs):
        if os.path.samefile(filename, path):
            reads.append(filename)
        return builtins.open(filename, *args, **kwargs)

    monkeypatch.setattr(hmr, 'open', tracked_open, raising=False)
    ctx = Context()
    service = hmr.ConfigWatcherService(ctx, {'base': str(tmp_path)})
    try:
        await service.register_config(str(path), lambda: changes.put_nowait(path.read_text(encoding='utf-8')))
        assert await asyncio.wait_for(changes.get(), 2) == 'value: 1\n'
        reads.clear()
        await asyncio.sleep(0.15)
        assert len(reads) <= 2
        path.write_text('value: 2\n', encoding='utf-8')
        os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
        assert await asyncio.wait_for(changes.get(), 2) == 'value: 2\n'
    finally:
        await service._async_teardown()
        await ctx.fiber.dispose()


@pytest.mark.asyncio
async def test_real_profile_watchers_recompose_and_replace_their_own_provider(tmp_path):
    rows = await asyncio.wait_for(observe(tmp_path/'observations'), 35)
    assert rows == [
        dict(step='ready', before='initial', value='edited-before-ready'),
        dict(step='home', value='home'),
        dict(step='home-unlink', value='edited-before-ready'),
        dict(step='dependencies-only', reloaded=False),
        dict(step='bundles', bundled=True, value='edited-before-ready'),
        dict(step='unchanged-inputs', reloaded=False),
        dict(step='provider-replacement', old_active=False, value='after-hmr-replacement'),
        dict(mode='cancel', before='initial', value=None, active=False),
    ]
