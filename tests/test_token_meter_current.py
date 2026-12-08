"""Complete current measurements, durable projection checkpoints and atomic replay."""
import json
from pathlib import Path

import pytest

from scripts.oracles.agent_loop_current_python import execute as units
from scripts.oracles.agent_machine_current_python import execute as machine
from scripts.oracles.session_format_python import decode
from dsh.llm.token_meter_current import CurrentTokenMeter
from dsh.core.session.current_session import CurrentSession
from dsh.llm.token_projections_current import CONTEXT_BREAKDOWN, CONTEXT_PRESSURE
from dsh.session.projections import SessionProjectionRegistry


ROOT=Path(__file__).resolve().parents[1]
JOURNEYS=json.loads((ROOT/'scripts/oracles/token_meter_current_cases.json').read_text(encoding='utf-8'))
UNITS=json.loads((ROOT/'scripts/oracles/token_meter_units_current_cases.json').read_text(encoding='utf-8'))


@pytest.mark.parametrize('case',JOURNEYS,ids=lambda case:case['case'])
def test_actual_source_measurement_and_projections(case):assert machine(case,decode)==case['expected']


@pytest.mark.parametrize('case',UNITS,ids=lambda case:case['case'])
def test_actual_source_pricing_and_checkpoint_admission(case):assert units(case,decode)==case['expected']


def test_fallible_replay_keeps_same_unread_event_and_previous_surface():
    class Restored:
        events=[dict(type='system/message',seq=0,data=dict(message=dict(role='system',content=[])),surfaceOp='append'),
                dict(type='system/message',seq=1,data=dict(message=dict(role='system',content=[])),surfaceOp=dict(op='replace',startSeq=8,endSeq=8))]
    session=Restored();meter=CurrentTokenMeter()
    for repeat in range(2):
        with pytest.raises(ValueError,match='invalid current range 8-8'):meter.measure(session)
        state=meter._states[session]
        assert state['consumedEvents']==1 and [node['seq'] for node in state['surface']]==[0]


def test_breakdown_checkpoint_detaches_and_retains_last_nonempty_system():
    definition=CONTEXT_BREAKDOWN
    state=definition['init']({},0)
    for seq,text in enumerate(('head','tail','')):
        state=definition['apply'](state,dict(type='system/message',seq=seq,surfaceOp='append',data=dict(message=dict(role='system',content=[dict(type='text',text=text)] if text else []))))
    before=state['breakdown']
    assert before==dict(systemTokens=5,toolsTokens=0,messageTokens=5)
    restored=definition['stateSchema'](state)
    restored['nodes'][0]['heuristicTokens']=100
    assert state['nodes'][0]['heuristicTokens']==5


@pytest.mark.asyncio
async def test_image_offload_reprices_current_occurrences_without_mutating_usage_anchor():
    from types import SimpleNamespace
    from dsh.compaction.image_offload import imageOffloadProjection
    from dsh.cordis.context import Context
    from dsh.llm.deepseek_image_pricing_current import imagePricing
    from scripts.rc022_image_offload_probe import image, message

    ctx = Context()
    try:
        pricing = imagePricing(dict(models=[dict(id='vision', inputModalities=['image'])]), 'vision')
        calls = []

        def price(blocks):
            calls.append([block.get('offloaded', False) for block in blocks])
            return pricing.priceImages(blocks)

        ctx.set_service('llm', SimpleNamespace(imageRequestPricing=lambda *_: SimpleNamespace(priceImages=price)))
        meter = CurrentTokenMeter(ctx)
        session = CurrentSession.create('images', format_version=4, projections=[imageOffloadProjection])
        block = image('same')
        user = session.append_event('user/message', message('image', [block, block]))
        session.append('step/start', dict(turn=1, step=1))
        session.append('request/header', dict(reason='initial', header=dict(config=dict(provider='p', model='vision'))))
        session.append_event('assistant/message', dict(turn=1, step=1, stream=[], message=dict(
            id='reply', role='assistant', source=dict(kind='model', provider='p', model='vision'), content=[])))
        before = meter.measure(session)
        assert calls[-2:] == [[False, False], [False, False]]
        session.append('image/offload', dict(targets=[dict(seq=user['seq'], imageIndexes=[1])]))
        live = meter.measure(session)
        assert calls[-2:] == [[False, True], [False, False]]
        assert live['baseline'] == before['baseline']
        assert live['surfaceTokens'] < before['surfaceTokens']
        assert live['nodes'][0]['heuristicTokens'] == before['nodes'][0]['heuristicTokens']
        cold = CurrentSession.from_restore(session.id, session.snapshotEvents(), session.header,
                                           0, format_version=4, projections=[imageOffloadProjection])
        assert meter.measure(cold) == dict(live, logRevision=len(cold.events))
    finally:
        await ctx.fiber.dispose()


@pytest.mark.asyncio
async def test_v4_meter_keeps_empty_developer_positions_and_replays_old_checkpoints():
    session = CurrentSession.create('developer-meter', format_version=4)
    for identity, content in [('empty', []), ('removed', [dict(type='tool-removal', toolName='echo')])]:
        session.append_event('developer/message', dict(turn=1, step=1, message=dict(
            id=identity, role='developer', source=dict(kind='tool-registry'), content=content)))
    nodes = CurrentTokenMeter().measure(session)['nodes']
    assert [node['seq'] for node in nodes] == list(session.surface.nodes)
    assert nodes[0]['tokens'] == 0 < nodes[1]['tokens']
    registry = SessionProjectionRegistry(format_version=4)
    for definition in (CONTEXT_PRESSURE, CONTEXT_BREAKDOWN):
        await registry.register(definition)
    old = {
        'contextPressure': dict(ver=4, seq=1, val=dict(surfaceTokens=0)),
        'contextBreakdown': dict(ver=4, seq=1, val=CONTEXT_BREAKDOWN['init']({}, 0)),
    }
    replayed = registry.restore(old, session.events, 0, session.header)
    assert replayed == registry.restore({}, session.events, 0, session.header)
    checkpoints = replayed['checkpoint']
    assert checkpoints['contextPressure']['val']['surfaceTokens'] == nodes[1]['tokens']
    assert checkpoints['contextBreakdown']['val']['breakdown']['messageTokens'] == nodes[1]['tokens']
    assert registry.restore(checkpoints, [], 2, session.header) == replayed
