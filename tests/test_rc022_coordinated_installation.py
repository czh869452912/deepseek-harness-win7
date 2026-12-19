"""Actual shipped rc022 installation, without candidate registry/anchor patches."""
import json
from types import SimpleNamespace

import pytest

from dsh.boot.profile_boot import run_profile, compose_profile
from dsh.core.abort import AbortController
from dsh.cordis.fiber import FiberState
from dsh.boot.profile import compose_entries


@pytest.mark.asyncio
async def test_web_restart_lists_saved_and_forked_titles_without_opening_logs(tmp_path, monkeypatch):
    home = str(tmp_path / 'home')
    monkeypatch.setenv('DSH_HOME', home)
    monkeypatch.setenv('DSH_TELEMETRY_MODE', 'DISABLED')
    signal = AbortController().signal

    async def start():
        return await run_profile(dict(profile='web', dshHome=home,
            args=['--host', '127.0.0.1', '--port', '0', '--no-open'], waitForExit=False))

    app = await start()
    ctx = app['ctx']
    try:
        await ctx.sessionController.create(dict(sessionId='saved', cwd=str(tmp_path), agentPreset='minimal'))
        session = ctx.sessions.get('saved')
        session.append('turn/start', dict(turn=1))
        session.append('user/message', dict(id='u', role='user', source=dict(kind='user'),
            content=[dict(type='text', text='hello')]), 'append')
        session.append('turn/end', dict(turn=1, reason=dict(kind='completed')))
        await ctx.sessionController.rename(dict(sessionId='saved', title='项目笔记'))
        child = (await ctx.sessionController.fork(dict(sessionId='saved')))['sessionId']
        assert ctx.sessions.get(child).inheritedEventCount > 0
        await ctx.sessionController.rename(dict(sessionId=child, title='Forked plan'))
        live = (await ctx.sessionController.list({}, signal))['items']
        recency = {row['sessionId']: row['updatedAt'] for row in live}
    finally:
        app['shutdown'].shutdown(0)
        await app['shutdown'].wait()

    app = await start()
    ctx = app['ctx']
    try:
        async def unexpected_open(*args, **kwargs):
            pytest.fail('Listing and reference completion must only use headers and cached projections')

        monkeypatch.setattr(ctx.sessionPersistence, 'open', unexpected_open)
        cold = (await ctx.sessionController.list({}, signal))['items']
        assert {row['sessionId']: row['updatedAt'] for row in cold} == recency
        titles = {'saved': '项目笔记', child: 'Forked plan'}
        assert {row['sessionId']: row['projections']['values']['title'] for row in cold} == titles
        for row in cold:
            assert row['projections']['kind'] == 'cached' and not row['blank']
            assert 'imageLimits' not in row['projections']['values']
        target = SimpleNamespace(id='target', session=SimpleNamespace(header=SimpleNamespace(cwd=str(tmp_path))))
        candidates = await ctx.sessionReferenceResolver.listCandidates(target, signal=signal)
        assert {row['sessionId']: row['displayTitle'] for row in candidates} == titles
        assert not ctx.agents.list() and not ctx.sessions.list()
    finally:
        app['shutdown'].shutdown(0)
        await app['shutdown'].wait()


@pytest.mark.asyncio
async def test_shipped_web_mounts_every_preset_and_executes_python_ptc(tmp_path, monkeypatch):
    monkeypatch.setenv('DSH_HOME', str(tmp_path / 'home'))
    monkeypatch.setenv('DSH_TELEMETRY_MODE', 'DISABLED')
    app = await run_profile(dict(profile='web', dshHome=str(tmp_path / 'home'),
        args=['--host', '127.0.0.1', '--port', '0', '--no-open'], waitForExit=False))
    ctx = app['ctx']
    try:
        failed = [entry.id for entry in ctx.loader.entries()
                  if entry.fiber is not None and entry.fiber.state == FiberState.FAILED]
        assert not failed
        assert {row['id'] for row in (await ctx.agentPresets.remoteExportList())['presets']} == {'minimal', 'standard', 'ptc', 'cordis'}
        for preset in ['minimal', 'standard', 'ptc', 'cordis']:
            await ctx.sessionController.create(dict(sessionId='installed-' + preset,
                cwd=str(tmp_path), agentPreset=preset))
        agent = ctx.agents.get('installed-ptc')
        runtime = ctx.ptcRuntime
        assert runtime.language == 'python' and not runtime.retainsState
        result = await ctx.tools.execute(dict(agent=agent, signal=AbortController().signal,
            calls=[dict(type='tool-call', id='installed-code', name='run_code', arguments=json.dumps(
                dict(code='return await tools.schedule_list({})', description='Read schedule through installed Python PTC')))]))
        assert result['results'][0]['result'].is_error is False
        graph = ctx.clientModules.graph()
        assert graph['entries'] and graph['batches']
        assert ctx.typert.getPackage('@deepseek-ai/dsh-api-terminal-controller') is not None
    finally:
        app['shutdown'].shutdown(0)
        await app['shutdown'].wait()


@pytest.mark.asyncio
async def test_shipped_profiles_compose_explicit_win7_adaptations(tmp_path):
    for profile in ['minimal', 'standard', 'creative', 'acp', 'sdk', 'web', 'headless']:
        composed = await compose_profile(profile, dsh_home=str(tmp_path / profile))
        entries = compose_entries([composed.all_patches()])
        assert entries
        rows = {entry['id']: entry for entry in entries}
        if profile in ['minimal']:
            assert rows['tool-fs']['disabled'] and rows['tool-working-directory']['disabled']
            assert rows['str-replace-editor']['name'] == '@deepseek-ai/dsh-tool-str-replace-editor'
        else:
            assert rows['ptc-runtime']['disabled']
            assert rows['win7-ptc-runtime']['name'] == '@deepseek-win7/dsh-ptc-runtime-python'
        if profile == 'creative':
            assert not rows['tool-cordis'].get('disabled', False)
