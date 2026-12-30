"""Filesystem operations use the calling session's workspace and sandbox."""
from pathlib import Path
import tempfile

import pytest

from canonical_web_fixture import web_context, close_web_context
from dsh.core.tools import ToolExecutionInput
from dsh.core.abort import NEVER_ABORTED
from dsh.sandbox.roots_current import writable_roots
from dsh.sandbox.sandbox_policy import set_sandbox_mode


@pytest.fixture
def session_workspaces():
    # Like upstream fs-sandbox.spec.ts, keep both siblings outside every
    # automatic temp grant. The full release runner puts tmp_path in TEMP.
    grants = [Path(p).resolve() for p in writable_roots(dict(mode='workspace-write', workspaceRoot='/tmp'))]
    output = Path(__file__).resolve().parents[1] / '.goose' / 'out'
    output.mkdir(parents=True, exist_ok=True)
    parent = output.resolve()
    if any(root == parent or root in parent.parents for root in grants):
        parent = Path.home().resolve()
    with tempfile.TemporaryDirectory(prefix='web-fs-', dir=str(parent)) as folder:
        base = Path(folder).resolve()
        assert all(root != base and root not in base.parents for root in grants)
        yield base


@pytest.mark.asyncio
async def test_web_filesystem_cwd_and_policy_are_per_session(tmp_path, session_workspaces):
    ctx = await web_context(tmp_path / 'home')
    try:
        agents = []
        for name in ('first', 'second'):
            workspace = session_workspaces / name
            workspace.mkdir()
            await ctx.get('sessionController').create(dict(sessionId=name, cwd=str(workspace), agentPreset='standard'))
            agents.append(ctx.get('agents').get(name))
        tools = ctx.get('tools')
        serial = [0]

        async def call(agent, name, **args):
            serial[0] += 1
            return await tools.execute(ToolExecutionInput('fs-%s' % serial[0], name, args,
                                                         agent=agent, signal=NEVER_ABORTED))

        for agent, content in zip(agents, ('first content', 'second content')):
            result = await call(agent, 'write', file_path='same-name.txt', content=content)
            assert not result.is_error, result.content
            path = session_workspaces / agent.id / 'same-name.txt'
            assert path.read_text(encoding='utf-8') == content
            read = await call(agent, 'read', file_path='same-name.txt')
            assert content in str(read.content)
            edited = await call(agent, 'edit', file_path='same-name.txt', old_string=content, new_string='edited ' + content)
            assert not edited.is_error, edited.content
            assert path.read_text(encoding='utf-8') == 'edited ' + content

        outside = session_workspaces / 'second' / 'forbidden.txt'
        denied = await call(agents[0], 'write', file_path=str(outside), content='must not cross workspace')
        assert denied.is_error and denied.error['info']['code'] == 'FS_SANDBOX_DENIED'
        assert not outside.exists()

        with tempfile.TemporaryDirectory(prefix='web-fs-temp-') as folder:
            # workspace-write grants platform temp even outside the session workspace.
            temp = Path(folder) / 'allowed.txt'
            allowed = await call(agents[0], 'write', file_path=str(temp), content='temporary')
            assert not allowed.is_error, allowed.content
            assert temp.read_text(encoding='utf-8') == 'temporary'
            set_sandbox_mode(agents[0].session, 'read-only')
            denied = await call(agents[0], 'write', file_path=str(Path(folder) / 'denied.txt'), content='must not write')
            assert denied.is_error and denied.error['info']['code'] == 'FS_SANDBOX_DENIED'
            assert not (Path(folder) / 'denied.txt').exists()

        denied = await call(agents[0], 'write', file_path='denied.txt', content='must not write')
        assert denied.is_error and denied.error['info']['code'] == 'FS_SANDBOX_DENIED'
        assert not (session_workspaces / 'first' / 'denied.txt').exists()
        allowed = await call(agents[1], 'write', file_path='still-writable.txt', content='second session')
        assert not allowed.is_error, allowed.content
        assert (session_workspaces / 'second' / 'still-writable.txt').read_text(encoding='utf-8') == 'second session'
    finally:
        await close_web_context(ctx)
