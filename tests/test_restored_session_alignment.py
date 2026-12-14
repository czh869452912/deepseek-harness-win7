"""Issue 20/21 regressions through the released v4 JSONL codec."""
import gc
import weakref
from types import SimpleNamespace as NS

import pytest

from dsh.compaction.current import CurrentCompactionEngine, CurrentToolResultPruner
from dsh.compaction.tool_pairing import tool_pairing_balanced_before as before, tool_pairing_balanced_after as after
from dsh.cordis import Context
from dsh.core.session.current_session import CurrentSession
from dsh.goal.current import CurrentToolGoal
from dsh.interaction.commands import normalize_result
from dsh.llm.pi_completions_messages import convert_messages
from dsh.llm.pi_replay import replay_state, to_pi_assistant
from dsh.session.jsonl_current import eventLines, header_bytes, scanLog


def restored():
    session = CurrentSession.create('reload', format_version=4)
    session.append('turn/start', dict(turn=1))
    session.append('request/header', dict(reason='initial', header=dict(config=dict(provider='deepseek', model='m'))))
    session.append('user/message', dict(id='u', role='user', source=dict(kind='user'),
                   content=[dict(type='text', text='prompt')]), surface_op='append')
    session.append('step/start', dict(turn=1, step=1))
    replay = replay_state(dict(api='openai-completions', provider='deepseek', model='m', stopReason='toolUse',
        content=[dict(type='thinking', thinkingSignature='reasoning_content'), dict(type='text'), dict(type='toolCall')]))
    message = dict(id='a', role='assistant', source=dict(kind='model', provider='deepseek', model='m', replayState=replay),
                   content=[dict(type='reasoning', text='thought'), dict(type='text', text='answer'),
                            dict(type='tool-call', name='echo', id='c', arguments='{}')])
    session.append('assistant/message', dict(message=message, turn=1, step=1, stream=[]), surface_op='append')
    session.append('tool/call', dict(turn=1, step=1, callId='c', name='echo', arguments='{}'))
    tool = dict(id='t', role='tool', source=dict(kind='tool', callId='c'), toolCallId='c',
                content=[dict(type='text', text='x' * 500)])
    session.append('tool/result', dict(turn=1, step=1, message=tool), surface_op='append')
    session.append('step/end', dict(turn=1, step=1))
    session.append('turn/end', dict(turn=1, reason=dict(kind='completed')))
    session.append('user/message', dict(id='tail', role='user', source=dict(kind='user'),
                   content=[dict(type='text', text='recent')]), surface_op='append')
    wire = header_bytes(session.header, 0, 4) + (eventLines(session.events, 4) + '\n').encode('utf-8')
    data = scanLog(wire, 4)
    result = CurrentSession.from_restore('reload', data['events'], data['meta'], data['inheritedEventCount'], format_version=4)
    assert result.surface.nodes == [2, 4, 6, 9]
    assert type(result.surface.nodes[1]) is float
    return result


@pytest.mark.asyncio
@pytest.mark.parametrize('manual', [True, False])
async def test_restored_compaction_commits_and_rebuilds_tool_cuts(manual):
    session = restored()
    ctx = Context()
    ctx.set_service('tokenMeter', NS(
        measure=lambda s: dict(nodes=[dict(seq=i, tokens=1000, heuristicTokens=1000) for i in s.surface.nodes]),
        estimate_message=lambda _: 10))
    engine = CurrentCompactionEngine(ctx=ctx, config=dict(auto=False))
    pruner = CurrentToolResultPruner(ctx=ctx, config=dict(thresholdChars=128, headChars=16, tailChars=8))

    async def summarize(request, agent, signal):
        assert [m['role'] for m in request['messages']] == ['user', 'assistant', 'tool']
        return dict(summary=[dict(type='text', text='checkpoint')], provider='deepseek', model='m')

    async def maintenance(run):
        return await run(None)

    engine.summarize = summarize
    agent = NS(session=session, status='idle', run_maintenance=maintenance)
    try:
        assert before(session, 4) and not after(session, 4) and after(session, 6)
        if manual:
            result = await engine.compact_now(agent)
            assert result['shadowedSeqs'] == [2, 4, 6]
        else:
            session.append('turn/start', dict(turn=2))
            result = await engine.compact_if_needed(agent, trigger='context-overflow')
            assert result['shadowedSeqs'][:2] == [2, 4]
            assert result['shadowedSeqs'][2] > 9
            assert not pruner.prune_session(session)['pruned']
        assert after(session, 9)
        with pytest.raises(ValueError, match='not found'):
            before(session, 4)
    finally:
        await ctx.fiber.dispose()


def test_restored_replay_keeps_reasoning_in_its_own_request_field():
    msg = restored().eventAt(4)['data']['message']
    warnings = []
    native = to_pi_assistant(msg, warnings.append)
    model = dict(provider='deepseek', api='openai-completions', id='m', input=['text'])
    row = convert_messages(model, dict(messages=[native]), {})[0]
    assert not warnings
    assert row['reasoning_content'] == 'thought' and row['content'] == 'answer'


@pytest.mark.parametrize('version', [True, False, '2', 2.1, 3, None])
def test_invalid_replay_still_degrades(version):
    msg = restored().eventAt(4)['data']['message']
    source = msg['source']
    replay = source['replayState']
    bad = dict(replay, response=dict(replay['response'], version=version))
    warnings = []
    native = to_pi_assistant(dict(msg, source=dict(source, replayState=bad)), warnings.append)
    assert native['api'] == 'dsh-foreign' and 'unsupported version' in warnings[0]


def test_balance_cache_is_incremental_atomic_and_weak():
    class Session:
        def eventAt(self, seq):
            self.reads += 1
            return self.events.get(seq)

    session = Session()
    session.reads = 0
    session.surface = NS(nodes=[0.0], replaceGeneration=0)
    session.events = {0: dict(seq=0, type='user/message')}
    for _ in range(100):
        assert after(session, 0)
    assert session.reads == 1
    session.surface.nodes.extend([1.0, 2.0])
    session.events[1] = dict(seq=1, type='user/message')
    for event, diagnostic in [(None, 'no matching session event'), (dict(seq=3), 'no matching session event'),
                              (dict(seq=2, type='tool/result'), 'no matching tool-call')]:
        session.events[2] = event
        with pytest.raises(ValueError, match=diagnostic):
            before(session, 0)
    session.events[2] = dict(seq=2, type='user/message')
    assert after(session, 2) and session.reads == 9
    session.surface.nodes.pop()
    with pytest.raises(ValueError, match='not found'):
        after(session, 2)
    ref = weakref.ref(session)
    del session
    gc.collect()
    assert ref() is None


def test_goal_boundary_and_command_reference_use_session_numbers():
    agent = NS(session=restored(), id='a', status='running')
    agents = NS(get=lambda _: agent, current_initiator=lambda: agent)
    projections = NS(stateOf=lambda *_: dict(openTurnStartSeq=0.0))
    ctx = dict(agents=agents, sessionProjections=projections)
    _, events = CurrentToolGoal.execution(NS(ctx=ctx), NS(agent=agent))
    assert events[0]['type'] == 'request/header'
    assert normalize_result('probe', dict(kind='success', sourceEventSeq=4.0))['sourceEventSeq'] == 4
    for value in (-0.0, -1, 1.5, True, '4', 2 ** 53):
        with pytest.raises(TypeError):
            normalize_result('probe', dict(kind='success', sourceEventSeq=value))


def test_auto_review_reads_restored_surface_and_new_step():
    from dsh.interaction.auto_review_snapshot import snapshot_auto_review

    session = restored()
    schema = dict(name='probe', description='probe', parameters=dict(type='object'))
    session.append('turn/start', dict(turn=2))
    session.append('request/header', dict(reason='change',
                   header=dict(config=dict(provider='deepseek', model='m'), tools=[schema])))
    session.append('step/start', dict(turn=2, step=1))
    call = dict(type='tool-call', id='next', name='probe', arguments='{}')
    session.append('assistant/message', dict(turn=2, step=1, stream=[],
                   message=dict(role='assistant', source=dict(kind='model', provider='deepseek', model='m'),
                                content=[call])), surface_op='append')
    session.append('tool/call', dict(turn=2, step=1, callId='next', name='probe', arguments='{}'))
    execution = NS(name='probe', arguments={}, rootCallId='next', callId='next', parent=None)
    snapshot = snapshot_auto_review(NS(session=session), execution, 'C:/work', {})
    assert any(row.get('name') == 'echo' for row in snapshot['history'])


def test_command_invariant_accepts_restored_sequence():
    from dsh.interaction.invariant import install

    class Session:
        events = [dict(type='turn/start', seq=0.0),
                  dict(type='command/run', seq=1.0, data=dict(commandId='command')),
                  dict(type='command/done', seq=2.0,
                       data=dict(commandId='command', kind='success', sourceEventSeq=0.0))]

    install(NS(sessions=NS(list=lambda: [Session()])), pytest.fail)


@pytest.mark.asyncio
async def test_restored_fork_and_page_use_integer_offsets():
    from dsh.api.session_commands_current import CurrentSessionCommands
    from dsh.api.session_history import paginate, validate_request

    session = restored()
    source = NS(header=session.header, events=session.events, dispose=lambda: None)
    children = []

    async def observe(_):
        return source

    async def compose(_):
        return dict(setup=None)

    async def create(request):
        children.append(request)

    ctx = dict(sessionQuery=NS(observeSession=observe), workspaceRegistry=NS(list=lambda: []),
               agents=NS(create=create), agentDefaultModel=NS(currentSelection=lambda: dict(provider='p', model='m')))
    commands = CurrentSessionCommands(ctx, NS(composeAgent=compose, presetForObservation=lambda _: None))
    await commands.fork(dict(sessionId='reload', atSeq=4.0))
    assert children[0]['inheritedEventCount'] == len(session.events)
    validate_request(dict(throughSeq=9.0, beforeSeq=10.0, maxMessages=1.0), True)
    rows, more = paginate(session.events, before=10.0, maximum=1.0, through=9.0)
    assert more and [row['seq'] for row in rows] == [9]
