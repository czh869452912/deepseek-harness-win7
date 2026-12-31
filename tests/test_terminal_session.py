import asyncio
from contextlib import asynccontextmanager
import os
import sys
from types import SimpleNamespace

import pytest

from dsh.core.abort import AbortController
from dsh.core.timeout import TimeoutReason
from dsh.terminal.local import DEFAULTS, LocalTerminalPlugin
from dsh.terminal.service import TerminalSessionService, TerminalError
from dsh.terminal.session import LocalTerminalSession
from dsh.terminal.text import BoundedTextBuffer
from dsh.subprocess.local import LocalSubprocessRuntime
from dsh.sandbox.sandbox_policy import SandboxPolicyService, set_sandbox_mode
from test_subagent_in_process import setup


def test_scrollback_pages_preserve_empty_lines_and_utf8_clipping():
    scrollback = BoundedTextBuffer(8192, 1030)
    scrollback.append('dropped\nfirst\n' + 'line\n' * 1027 + '中🙂\n')
    session = SimpleNamespace(scrollback=scrollback, config=dict(maxReadBytes=5))
    read = LocalTerminalSession.read

    assert read(session, dict(offset=0, count=1)) == dict(
        text='', totalLines=1030, lineBegin=0, lineEnd=0, truncated=True)
    assert read(session, dict(offset=0, count=2)) == dict(
        text='🙂\n', totalLines=1030, lineBegin=0, lineEnd=2, truncated=True)
    assert read(session, dict(offset=1029, count=2)) == dict(
        text='first', totalLines=1030, lineBegin=1029, lineEnd=1030, truncated=True)
    assert read(session, dict(offset=1030, count=1)) == dict(
        text='', totalLines=1030, lineBegin=1030, lineEnd=1030, truncated=True)


@asynccontextmanager
async def recording_session():
    read_fd, write_fd = os.pipe()
    output = os.fdopen(read_fd, 'rb', buffering=0)
    done = asyncio.get_running_loop().create_future()
    actions = []

    async def write(text):
        actions.append(('write', text))

    async def interrupt():
        actions.append(('interrupt', None))

    async def terminate():
        os.close(write_fd)
        done.set_result(SimpleNamespace(exitCode=0, signal=None))

    terminal = SimpleNamespace(output=output, pid=1, done=done, write=write,
                               interrupt=interrupt, terminate=terminate)
    session = LocalTerminalSession(terminal, dict(DEFAULTS, idleSilenceMs=10, pollIntervalMs=5))
    try:
        yield session, actions
    finally:
        await session.close('test')
        output.close()


@pytest.mark.asyncio
@pytest.mark.parametrize('reason', [RuntimeError('caller cancelled'), None,
                                    TimeoutReason('PERSISTENT_PWSH_TIMEOUT', 700)])
async def test_cancelled_poll_rejects_before_write_without_exposing_reason(reason):
    async with recording_session() as (session, actions):
        controller = AbortController()
        first = session.startSend(dict(text='first', submit=True, signal=controller.signal))
        assert (await first.done)['waitReason'] == 'inferred_idle'
        assert not controller.signal._listeners
        controller.abort(reason)
        with pytest.raises(RuntimeError, match='^PTY send aborted before write$') as caught:
            session.startSend(dict(text='', submit=False, signal=controller.signal))
        assert caught.value.name == 'AbortError'
        assert not hasattr(caught.value, 'code')
        assert actions == [('write', 'first\r')]
        assert session.active is None


@pytest.mark.asyncio
@pytest.mark.parametrize('adapter', ['signal', 'event'])
async def test_cancellation_before_driver_turn_prevents_input_and_interrupts_once(adapter):
    async with recording_session() as (session, actions):
        controller, event = AbortController(), asyncio.Event()
        signal = controller.signal if adapter == 'signal' else event
        operation = session.startSend(dict(text='cancelled', submit=True, signal=signal))
        if adapter == 'signal':
            controller.abort(RuntimeError('cancel'))
            assert operation.cancel_requested
        else:
            event.set()
        assert (await operation.done)['waitReason'] == 'inferred_idle'
        assert actions == [('interrupt', None)]
        await session.startSend(dict(text='next', submit=True)).done
        assert actions == [('interrupt', None), ('write', 'next\r')]


@pytest.mark.asyncio
@pytest.mark.skipif(sys.platform != 'win32', reason='WinPTY startup')
@pytest.mark.parametrize('before_spawn', [True, False])
async def test_startup_retains_abort_identity_and_rolls_back_unpublished_session(monkeypatch, before_spawn):
    from dsh.terminal import local

    controller = AbortController()
    reason = RuntimeError('spawn cancelled')
    events = []

    async def spawn(spec):
        events.append('spawn')
        controller.abort(reason)
        return object()

    async def close(reason):
        events.append(reason)

    def unexpected(request):
        pytest.fail('cancelled startup submitted a command')

    policy = SimpleNamespace(resolve=lambda _: dict(mode='danger-full-access', workspaceRoot=os.getcwd()))
    services = dict(sandboxPolicy=policy, subprocess=SimpleNamespace(spawn_terminal=spawn))
    backend = local.LocalTerminalBackend(SimpleNamespace(get=services.get), dict(
        DEFAULTS, shellDialect='pwsh', shellPath='powershell.exe', shellArgs=[]))
    monkeypatch.setattr(backend, 'fence', lambda owner: None)
    monkeypatch.setattr(local, 'LocalTerminalSession',
                        lambda terminal, config: SimpleNamespace(startSend=unexpected, close=close))
    if before_spawn:
        controller.abort(reason)
    owner = SimpleNamespace(id='owner', session=object())
    with pytest.raises(RuntimeError) as caught:
        await backend.spawn(dict(owner=owner, sessionId='init', signal=controller.signal))
    assert caught.value is reason
    assert events == ([] if before_spawn else ['spawn', 'PTY startup failed'])


@pytest.mark.asyncio
async def test_persistent_pwsh_aborted_followup_poll_resets_owner(tmp_path, monkeypatch):
    from dsh.terminal.authorized import AuthorizedPersistentPwshPlugin
    from scripts.rc022_subagent_fixture import setup as setup_current

    fixture = await setup_current(tmp_path / 'fixture', directory=tmp_path)
    ctx = fixture.ctx
    controller = AbortController()
    polls = []
    try:
        await ctx.plugin(TerminalSessionService)
        async with recording_session() as (session, actions):
            start = session.startSend

            def send(request):
                polls.append(request['submit'])
                if not request['submit']:
                    controller.abort(RuntimeError('cancel between sends'))
                return start(request)

            async def spawn(spec):
                return session

            monkeypatch.setattr(session, 'startSend', send)
            ctx.terminals.registerBackend(SimpleNamespace(type='stub', spawn=spawn))
            plugin = await ctx.plugin(AuthorizedPersistentPwshPlugin, dict(backendType='stub'))
            handle = await ctx.agents.create(dict(sessionId='gap', meta=dict(cwd=str(tmp_path)),
                                                 agentOptions=dict(provider='script', model='model')))
            execution = SimpleNamespace(agent=handle.agent, signal=controller.signal)
            with pytest.raises(RuntimeError, match='^PTY send aborted before write$') as caught:
                await asyncio.wait_for(ctx.tools.get('pwsh').execute(dict(command='slow'), execution), 5)
            assert caught.value.name == 'AbortError'
            assert polls == [True, False]
            assert [kind for kind, _ in actions] == ['write']
            assert session.closing and not ctx.terminals.list(handle.agent)
            assert not plugin.plugin.live and not plugin.plugin.pending
            await handle.dispose()
    finally:
        await ctx.fiber.dispose()


@pytest.mark.asyncio
async def test_deadline_does_not_release_unfinished_write_and_decoder_flushes():
    read_fd, write_fd = os.pipe()
    output = os.fdopen(read_fd, 'rb', buffering=0)
    gate = asyncio.Event()
    done = asyncio.get_running_loop().create_future()
    async def write(text):
        await gate.wait()
    async def terminate():
        gate.set()
        os.close(write_fd)
        done.set_result(SimpleNamespace(exitCode=1, signal=None))
    terminal = SimpleNamespace(output=output, pid=1, done=done, write=write, terminate=terminate)
    session = LocalTerminalSession(terminal, dict(DEFAULTS, timeoutMs=30, pollIntervalMs=5))
    try:
        operation = session.startSend(dict(text='blocked', submit=True))
        os.write(write_fd, b'prefix\xe4')
        assert (await operation.done)['waitReason'] == 'timeout'
        with pytest.raises(TerminalError, match='draining write'):
            session.startSend(dict(text='another', submit=True))
        gate.set()
        await session.driver
        await session.close('test')
        assert session.status()['kind'] == 'exited'
        # The session drains decoded output through EOF on natural termination.
        assert 'prefix' in session.read()['text']
    finally:
        await session.close('test')
        output.close()


@pytest.mark.asyncio
@pytest.mark.skipif(sys.platform != 'win32', reason='native WinPTY console')
async def test_actual_powershell_backend_persists_state_fences_policy_and_disposes(tmp_path):
    ctx, _, owner = await setup()
    await ctx.plugin(SandboxPolicyService, dict(mode='danger-full-access', workspaceRoot=str(tmp_path)))
    runtime = LocalSubprocessRuntime(ctx)
    await ctx.plugin(TerminalSessionService)
    backend = await ctx.plugin(LocalTerminalPlugin, dict(shellDialect='pwsh', idleSilenceMs=500, timeoutMs=10000))
    terminals = ctx.get('terminals')
    try:
        spawned = await asyncio.wait_for(terminals.spawn(owner.agent, dict(type='shell')), 15)
        identity = spawned['sessionId']
        async def command(text):
            result = await terminals.startSend(owner.agent, identity, dict(text=text, submit=True)).done
            assert result['waitReason'] == 'inferred_idle'
            return result['viewport']
        await command('$persisted = 98765')
        out = await command("Write-Output ('VALUE=' + $persisted); Write-Output ('中' + '文')")
        assert 'VALUE=98765' in out and '中文' in out
        with pytest.raises(RuntimeError, match='cannot change sandbox mode'):
            set_sandbox_mode(owner.agent.session, 'read-only')
        assert runtime.terminals
        await owner.dispose()
        assert not runtime.terminals and not terminals.hasOwnerActivity(owner.agent)
    finally:
        await owner.dispose()
        await ctx.fiber.dispose()
