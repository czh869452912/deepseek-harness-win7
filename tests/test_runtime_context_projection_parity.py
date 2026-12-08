import pytest

from dsh.cordis.context import Context
from dsh.core.runtime_context import CLEARED, RuntimeContextProjection, SOURCE
from dsh.core.session import SessionPlugin
from dsh.core.runtime_context_current import RuntimeContextProjection as CurrentRuntimeContextProjection
from dsh.core.runtime_v4 import SessionV4Plugin
from dsh.core.session.current_session import CurrentSession


def _session():
    ctx = Context()
    SessionPlugin().apply(ctx)
    return ctx, ctx.get("sessions").create("runtime-context-parity")


def test_empty_projection_is_uninitialized_until_context_exists():
    ctx, session = _session()
    projection = RuntimeContextProjection(ctx, session)
    assert projection.retained is None
    assert projection.project("", []) is None


def test_replacement_of_retained_snapshot_emits_next_snapshot():
    ctx, session = _session()
    first = session.append(
        "user/message",
        {"content": [{"type": "text", "text": "old"}], "source": {"kind": "plugin", "plugin": SOURCE}},
        surface_op="append",
    )
    projection = RuntimeContextProjection(ctx, session)
    session.append(
        "user/message",
        {"content": [{"type": "text", "text": "unrelated"}], "source": {"kind": "plugin", "plugin": "other"}},
        surface_op={"op": "replace", "start": 0, "end": 0},
        source_event_seqs=[first["seq"]],
    )
    assert projection.retained is None
    candidate = projection.project("new", [{"name": "policy", "text": "new"}])
    assert candidate["content"][0]["text"] == "new"


def test_empty_active_context_uses_cleared_marker_after_eviction():
    ctx, session = _session()
    first = session.append(
        "user/message",
        {"content": "old", "source": {"kind": "plugin", "plugin": SOURCE}},
        surface_op="append",
    )
    projection = RuntimeContextProjection(ctx, session)
    session.append(
        "user/message",
        {"content": "other", "source": {"kind": "plugin", "plugin": "other"}},
        surface_op={"op": "replace", "start": 0, "end": 0},
        source_event_seqs=[first["seq"]],
    )
    candidate = projection.project("", [])
    assert candidate["content"][0]["text"] == CLEARED


@pytest.mark.asyncio
async def test_v4_runtime_context_evicted_by_developer_replacement():
    ctx = Context()
    try:
        await ctx.plugin(SessionV4Plugin)
        session = ctx.sessions.create('evicted')
        live = CurrentRuntimeContextProjection(ctx, session)
        sections = [dict(key='policy', text='context')]
        first = session.append_event('user/message', live.project('', sections))
        assert live.project('', sections) is None
        session.append('developer/message', dict(turn=1, step=1, message=dict(
            id='developer', role='developer', source=dict(kind='tool-registry'), content=[])),
            surface_op=dict(op='replace', startSeq=first['seq'], endSeq=first['seq']),
            source_event_seqs=[first['seq']])
        restored = CurrentSession.create('restored', session.snapshotEvents(), format_version=4)
        cold = CurrentRuntimeContextProjection(ctx, restored)
        assert live.project('', sections)['content'] == cold.project('', sections)['content']
        session.append_event('user/message', live.project('', sections))
        assert live.project('', sections) is None
    finally:
        await ctx.fiber.dispose()
