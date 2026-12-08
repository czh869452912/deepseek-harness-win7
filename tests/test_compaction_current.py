"""Current system head survives a real auxiliary LLM call and v3 commit."""
import asyncio
import hashlib
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

import pytest

from dsh.compaction.current import CurrentCompactionEngine, select_compactable_range
from dsh.host.desktop.process import compaction_diagnostics
from scripts.oracles.agent_loop_current_python import execute
from scripts.oracles.session_format_python import decode
from scripts.oracles.generate_agent_machine_current_cases import response
from scripts.oracles.agent_machine_current_python import ScriptAdapter
from scripts.oracles.generate_agent_loop_current_cases import message
from tests.test_agent_machine_current import mount
from dsh.core.abort import AbortController
from dsh.cordis.environment import LaunchEnvironmentSnapshot
from dsh.llm.pi_adapter import PiAiAdapter, native_profiles
from dsh.llm.pi_context import to_pi_context
from scripts.rc022_candidate_fixture import setup
from scripts.rc022_image_offload_probe import message as human_message


CASES=json.loads((Path(__file__).resolve().parents[1]/'scripts/oracles/compaction_current_cases.json').read_text(encoding='utf-8'))
BOUNDARY = json.loads((Path(__file__).resolve().parents[1] /
                       'scripts/oracles/compaction-pressure-boundary.json').read_text(encoding='utf-8'))


@pytest.mark.parametrize('case', BOUNDARY['cases'], ids=lambda case: str(case['retain']))
def test_pressure_retention_boundary_matches_original(case):
    nodes = [dict(seq=seq, tokens=tokens) for seq, tokens in enumerate(BOUNDARY['nodes'])]
    events = [dict(seq=seq, type='system/message' if seq == 0 else 'user/message')
              for seq in range(len(nodes))]
    session = SimpleNamespace(surface=SimpleNamespace(nodes=list(range(len(nodes)))),
                              events=events, eventAt=events.__getitem__)
    assert select_compactable_range(session, dict(nodes=nodes), case['retain']) == case['range']


@pytest.mark.parametrize('case',CASES,ids=lambda case:case['case'])
def test_actual_source_compaction_transaction(case):assert execute(case,decode)==case['expected']


@pytest.mark.asyncio
async def test_manual_summary_replays_system_once_and_commits_v3_range(tmp_path):
    ctx=await mount(tmp_path);requests=[]
    handle=await ctx.get('agents').create(dict(sessionId='compact',agentOptions=dict(provider='script',model='model')))
    session=handle.agent.session
    class Meter:
        def measure(self,subject):return dict(nodes=[dict(seq=seq,tokens=10000,heuristicTokens=10000) for seq in subject.surface.nodes])
        def estimate_message(self,value):return 1
    ctx.set_service('tokenMeter',Meter())
    ctx.on('llm/stream',lambda request,next:(requests.append(request),next())[1])
    try:
        head=session.append('system/message',dict(turn=1,step=1,message=dict(id='system',role='system',source=dict(kind='plugin',plugin='@deepseek-ai/dsh-system-prompt'),content=[dict(type='text',text='protected system')])),surface_op='append')
        first=session.append('user/message',message('earlier facts'),surface_op='append')
        tail=session.append('user/message',message('recent question'),surface_op='append')
        tools=[dict(name='test',description='test',parameters=dict(type='object',properties={}))]
        session.append('request/header',dict(header=dict(config=dict(provider='script',model='model'),tools=tools)))
        result=await CurrentCompactionEngine(config=dict(auto=False),ctx=ctx).compact_now(handle.agent)
        assert result['shadowedSeqs']==[first['seq']]
        assert head['seq'] in session.surface.nodes and tail['seq'] in session.surface.nodes
        assert first['seq'] not in session.surface.nodes
        assert requests[0]['messages'][0]['role']=='system'
        assert sum(message['role']=='system' for message in requests[0]['messages'])==1
        assert 'system' not in requests[0] and requests[0]['tools']==tools
        replacement=next(e for e in session.events if isinstance(e.get('surfaceOp'),dict))
        assert replacement['surfaceOp']==dict(op='replace',startSeq=first['seq'],endSeq=first['seq'])
    finally:await handle.dispose();await ctx.fiber.dispose()


@pytest.mark.asyncio
async def test_pruner_uses_current_surface_coordinates():
    from dsh.compaction.current import CurrentToolResultPruner
    from dsh.core.session.current_session import CurrentSession
    from dsh.cordis.context import Context
    from types import SimpleNamespace
    ctx=Context();ctx.set_service('tokenMeter',SimpleNamespace(estimate_message=lambda value:100))
    session=CurrentSession.create('prune')
    original=session.append('tool/result',dict(turn=1,step=1,message=dict(id='tool-result',role='user',source=dict(kind='tool',callId='call'),
        content=[dict(type='tool-result',toolCallId='call',content=[dict(type='text',text='x'*500)])])),surface_op='append')
    try:
        result=CurrentToolResultPruner(ctx=ctx,config=dict(thresholdChars=128,headChars=16,tailChars=8)).prune_session(session)
        assert result['pruned'][0]['originalSeq']==original['seq']
        replacement=session.eventAt(session.surface.nodes[0])
        assert replacement['surfaceOp']==dict(op='replace',startSeq=original['seq'],endSeq=original['seq'])
        assert len(replacement['data']['message']['content'][0]['content'][0]['text'])<128
    finally:await ctx.fiber.dispose()


@pytest.mark.asyncio
async def test_v4_tool_changes_allow_overflow_recovery_and_manual_compaction(tmp_path):
    class Adapter:
        def __init__(self):
            self.requests = []
            self.overflow = False

        async def resolve_model(self, provider, model, signal=None):
            return dict(provider=provider, id=model, name=model, toolUpdate='in-history',
                        context=dict(contextWindow=262144))

        async def stream(self, request):
            self.requests.append(request)
            if request.get('purpose') == 'compaction':
                chunks = response('summary checkpoint')
            elif len(self.requests) == 1:
                block = dict(type='tool-call', id='call-echo', name='echo', arguments='{}')
                chunks = [dict(type='block-start', index=0, blockType='tool-call'),
                          dict(type='tool-call-delta', index=0, id='call-echo', name='echo', argumentsDelta='{}'),
                          dict(type='block-end', index=0, block=block),
                          dict(type='finish', reason=dict(kind='tool-calls'))]
            elif self.overflow:
                self.overflow = False
                chunks = [dict(type='finish', reason=dict(kind='error', failure=dict(
                    code='CONTEXT_WINDOW_EXCEEDED', message='simulated overflow')))]
            else:
                chunks = response()
            for chunk in chunks:
                yield chunk

    ctx = await setup(tmp_path, extra=[
        ('token-meter', {}), ('compaction-tool-result-pruner', dict(thresholdChars=128, headChars=16, tailChars=8)),
        ('compaction-basic', dict(thresholdRatio=1, retainTokens=96)),
        ('commands', {}), ('command-compact', {}),
    ])
    adapter = Adapter()
    ctx.llm.registerAdapter(['issue18'], adapter)
    executed = []

    def register(name):
        def run(args, execution):
            executed.append(name)
            return 'tool output ' * 100
        return ctx.tools.register(dict(name=name, description=name, parameters=dict(type='object', properties={}),
            output=dict(schema=dict(type='string'), render=lambda args, value: [dict(type='text', text=value)]), execute=run))

    remove = register('echo')
    handle = await ctx.agents.create(dict(sessionId='issue18', agentOptions=dict(provider='issue18', model='m')))
    agent = handle.agent
    session = agent.session
    try:
        async def turn(text):
            agent.followup(human_message('turn-%s' % session.seq, [dict(type='text', text=text)]))
            await asyncio.wait_for(agent.whenIdle(), 5)
            assert session.events[-1]['data']['reason']['kind'] == 'completed'

        await turn('initial facts ' * 500)
        assert executed == ['echo']
        pi = to_pi_context(adapter.requests[1])
        result = next(row for row in pi['messages'] if row['role'] == 'toolResult')
        assert result['toolCallId'] == 'call-echo' and result['toolName'] == 'echo'

        register('second')
        await turn('additional facts ' * 500)
        remove()
        adapter.overflow = True
        await turn('retry after removing a tool ' * 500)
        updates = [event for event in session.events if event['type'] == 'developer/message']
        assert [event['data']['message']['content'][0]['type'] for event in updates] == [
            'tool-addition', 'tool-removal']
        assert any(event['type'] == 'compaction/prune' for event in session.events)
        assert sum(request.get('purpose') == 'compaction' for request in adapter.requests) == 1
        retry = adapter.requests[-1]
        assert any('summary checkpoint' in str(row['content']) for row in retry['messages'])
        summary = next(request for request in adapter.requests if request.get('purpose') == 'compaction')
        assert summary['toolHistory']['updates']

        await turn('facts for manual compaction ' * 500)
        operation = await ctx.commands.execute(agent, '/compact', [], AbortController().signal)
        assert operation.result['kind'] == 'success' and 'sourceEventSeq' in operation.result
        assert [node['seq'] for node in ctx.tokenMeter.measure(session)['nodes']] == list(session.surface.nodes)
    finally:
        await handle.dispose()
        await ctx.fiber.dispose()


@pytest.mark.asyncio
@pytest.mark.parametrize(('window', 'retain', 'expected_calls'), [
    (32768, None, ['reply', 'reply', 'summary', 'reply']),
    (65536, None, ['reply', 'reply', 'reply']),
    (32768, 26000, ['reply', 'reply', 'reply', 'reply']),
], ids=['32k-compacts', '64k-keeps-history', '32k-no-safe-range'])
async def test_v4_custom_window_pressure(tmp_path, window, retain, expected_calls):
    model = 'pressure-model'
    sampled_input = 27000
    checkpoint = 'compaction checkpoint'
    calls = []

    class Gateway(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            history = [row.get('content') for row in body['messages']]
            summary = any('acting as a compaction engine' in str(content) for content in history)
            high_pressure = len(calls) == 1 or (retain is not None and len(calls) == 2)
            prompt_tokens = sampled_input if high_pressure else 1000
            calls.append(dict(kind='summary' if summary else 'reply', history=history))
            frames = [
                dict(model=model, choices=[dict(index=0, finish_reason='stop',
                    delta=dict(content=checkpoint if summary else 'answer'))]),
                dict(model=model, choices=[], usage=dict(prompt_tokens=prompt_tokens,
                    completion_tokens=1, total_tokens=prompt_tokens + 1)),
            ]
            stream = ''.join('data: ' + json.dumps(frame) + '\n\n' for frame in frames)
            payload = (stream + 'data: [DONE]\n\n').encode('utf-8')
            self.send_response(200)
            self.send_header('Content-Type', 'text/event-stream')
            self.send_header('Content-Length', str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

    server = ThreadingHTTPServer(('127.0.0.1', 0), Gateway)
    worker = threading.Thread(target=lambda: server.serve_forever(poll_interval=.01), daemon=True)
    worker.start()
    ctx = adapter = handle = None
    try:
        config = {} if retain is None else dict(retainTokens=retain)
        ctx = await setup(tmp_path, extra=[('compaction-basic', config), ('token-meter', {})])
        ctx.set_service('launchEnvironment', LaunchEnvironmentSnapshot([
            dict(source='process', values=dict(ISSUE18_TEST_KEY='fixture'))]))
        profiles = native_profiles(dict(providers=dict(gateway=dict(
            api='openai-completions', baseURL='http://127.0.0.1:{}'.format(server.server_port),
            apiKeyEnv='ISSUE18_TEST_KEY', models=[dict(id=model, contextWindow=window, maxTokens=1024)]))))
        adapter = PiAiAdapter(ctx, profiles, durable_image_offload=True)
        ctx.llm.registerAdapter(['gateway'], adapter)
        handle = await ctx.agents.create(dict(sessionId='pressure', agentOptions=dict(provider='gateway', model=model)))
        agent = handle.agent
        session = agent.session

        async def turn(identity, text):
            agent.followup(human_message(identity, [dict(type='text', text=text)]))
            await asyncio.wait_for(agent.whenIdle(), 8)
            assert session.events[-1]['data']['reason']['kind'] == 'completed'

        await turn('older', 'older facts ' * 3000)
        if retain is None:
            ctx.tools.register(dict(name='added', description='added', parameters={},
                output=dict(schema=dict(type='string'), render=lambda *_: []), execute=lambda *_: 'ok'))
        await turn('recent', 'recent facts ' * 2400)
        assert any(event['type'] == 'developer/message' for event in session.events) == (retain is None)
        assert [call['kind'] for call in calls] == ['reply', 'reply']
        assert ctx.tokenMeter.measure(session)['totalTokens'] == sampled_input + 1

        with compaction_diagnostics(tmp_path):
            await turn('next', 'next question')
            if retain is not None:
                await turn('later', 'another question')
        log_path = tmp_path / 'logs' / 'compaction.jsonl'
        assert log_path.exists() == (retain is not None)
        if retain is not None:
            records = [json.loads(line) for line in log_path.read_text(encoding='utf-8').splitlines()]
            assert len(records) == 1
            record = records[0]
            assert record['reason'] == 'no_safe_range'
            assert (record['turn'], record['step']) == (3, 1)
            assert record['sessionRef'] == hashlib.sha256(session.id.encode('utf-8')).hexdigest()
            assert (record['provider'], record['model']) == ('gateway', model)
            assert (record['contextWindow'], record['thresholdTokens'], record['retainTokens']) == (32768, 26214, retain)
            assert record['pressureTokens'] == record['pressureBeforePrune'] == sampled_input + 1
            assert record['baselineKind'] == 'usage'
            assert not any(event['type'] == 'compaction/start' for event in session.events)
        assert [call['kind'] for call in calls] == expected_calls
        summaries = [event for event in session.events if event['type'] == 'compaction/summary']
        assert len(summaries) == expected_calls.count('summary')
        last_history = str(calls[-1]['history'])
        assert (checkpoint in last_history) == bool(summaries)
        assert ('older facts' in last_history) == (not summaries)
    finally:
        try:
            if handle is not None:
                await handle.dispose()
            if adapter is not None:
                await adapter.close()
            if ctx is not None:
                await ctx.fiber.dispose()
        finally:
            server.shutdown()
            server.server_close()
            worker.join()
