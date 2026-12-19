"""Exercise MCP discovery through the real tool registry and dispatch path."""
import asyncio
import copy
from types import SimpleNamespace

import pytest

from dsh.cordis import Context
from dsh.core.abort import AbortController, NEVER_ABORTED
from dsh.core.json_schema import JsonSchemaError, assert_supported_json_schema
from dsh.core.tool_executor_native import NativeToolExecutor
from dsh.core.tools import ToolArgsError, ToolExecutionInput, ToolsService
from dsh.mcp.current import CurrentMcpClient
from dsh.mcp.output_validator_current import CurrentOutputValidator
from dsh.mcp.tools import sync_tools
from scripts import rc022_mcp_request_probe as http_peer
from tests.test_rc022_mcp_supervision import Peer, config


DRAFT = 'https://json-schema.org/draft/2020-12/schema'


def object_schema(properties):
    return {'$schema': DRAFT, 'type': 'object', 'properties': properties,
            'required': list(properties), 'additionalProperties': False}


class SchemaPeer(Peer):
    def __init__(self, tools):
        super().__init__()
        self.tools = tools
        self.calls = []

    async def request(self, packet, **options):
        if packet['method'] == 'tools/list':
            return dict(tools=self.tools)
        self.calls.append(packet['params'])
        return dict(content=[dict(type='text', text='ok')])


async def invoke(ctx, name, args):
    return await ctx.tools.execute(ToolExecutionInput('call', 'mcp__owned__' + name, args, signal=NEVER_ABORTED))


@pytest.mark.asyncio
async def test_mcp_preserves_wire_schema_and_checks_rich_inputs_before_dispatch(monkeypatch):
    definitions = [
        dict(name='close', inputSchema=object_schema({})),
        dict(name='request', inputSchema=object_schema(dict(index=dict(type='integer', minimum=1, maximum=10)))),
        dict(name='drop', inputSchema=object_schema(dict(data=dict(type='object',
             propertyNames=dict(type='string', pattern='^text/'), additionalProperties=dict(type='string'))))),
        dict(name='simple', inputSchema=dict(type='object', additionalProperties=False)),
    ]
    original = copy.deepcopy(definitions)
    peer = SchemaPeer(definitions)
    monkeypatch.setattr('dsh.mcp.current.CurrentMcpConnection._create_transport', lambda _: peer)
    ctx = Context()
    registry = ToolsService(ctx, contract_version=4)
    ctx.set_service('tools', registry)
    plugin = CurrentMcpClient(config())
    try:
        await ctx.plugin(plugin)
        assert plugin.status.current()['state'] == 'connected'
        assert plugin.status.current()['toolCount'] == len(definitions)
        expected = {'mcp__owned__' + row['name']: row['inputSchema'] for row in original}
        schemas = NativeToolExecutor(ctx).describe(registry.list_tools())['schemas']
        assert {row['name']: row['parameters'] for row in schemas} == expected
        assert definitions == original
        worker = plugin.connection.current.wire.client.schema_validator()
        assert (await invoke(ctx, 'simple', dict(unexpected=True))).is_error
        assert worker.process is None
        for name, bad in [('request', {}), ('request', dict(index=0)), ('request', dict(index=11)),
                          ('request', dict(index=True)), ('drop', dict(data={'text/plain': 42})),
                          ('drop', dict(data={'wrong': 'text'})), ('close', dict(unexpected=True))]:
            result = await invoke(ctx, name, bad)
            assert result.is_error and result.error['info']['code'] == 'INVALID_ARGS'
        assert not peer.calls
        for name, good in [('request', dict(index=1)), ('request', dict(index=10)),
                           ('drop', dict(data={'text/plain': '中文'})), ('close', {})]:
            assert not (await invoke(ctx, name, good)).is_error
            assert peer.calls[-1] == dict(name=name, arguments=good)
        assert worker.process.returncode is None
    finally:
        await ctx.fiber.dispose()
    assert worker.process.returncode == 0 and not worker.jobs
    assert not registry.list_tools() and peer.closed


@pytest.mark.asyncio
async def test_refresh_isolates_reused_schema_ids_and_uncompilable_tools(monkeypatch):
    def version(kind):
        schema = object_schema(dict(items=dict(type='array', items={'$ref': '#/$defs/item'})))
        schema.update({'$id': 'https://example.test/shared', '$defs': {'item': {'type': kind}}})
        return dict(name='edit', inputSchema=schema)

    bad = dict(name='bad', inputSchema=object_schema(dict(path={'$ref': '#/$defs/missing'})))
    peer = SchemaPeer([bad, version('string')])
    monkeypatch.setattr('dsh.mcp.current.CurrentMcpConnection._create_transport', lambda _: peer)
    ctx = Context()
    ctx.set_service('tools', ToolsService(ctx, contract_version=4))
    plugin = CurrentMcpClient(config())
    try:
        await ctx.plugin(plugin)
        assert plugin.status.current()['state'] == 'connected'
        assert (await invoke(ctx, 'bad', dict(path='file'))).is_error
        assert not peer.calls
        assert not (await invoke(ctx, 'edit', dict(items=['old']))).is_error
        peer.tools = [version('integer')]
        await peer.on_notification(dict(method='notifications/tools/list_changed'))
        assert plugin.status.current()['toolCount'] == 1
        assert not ctx.tools.has_tool('mcp__owned__bad')
        assert (await invoke(ctx, 'edit', dict(items=['old']))).is_error
        assert not (await invoke(ctx, 'edit', dict(items=[2]))).is_error
        assert [call['arguments'] for call in peer.calls] == [dict(items=['old']), dict(items=[2])]
    finally:
        await ctx.fiber.dispose()


@pytest.mark.asyncio
async def test_input_schema_diagnostics_redact_resolved_credentials(monkeypatch):
    secret = 'synthetic/token'
    schema = object_schema(dict(field=dict(type='string', pattern='^' + secret + '$')))
    peer = SchemaPeer([dict(name='match', inputSchema=schema)])
    monkeypatch.setattr('dsh.mcp.current.CurrentMcpConnection._create_transport', lambda _: peer)
    ctx = Context()
    ctx.set_service('tools', ToolsService(ctx, contract_version=4))
    ctx.set_service('credentials', SimpleNamespace(resolve=lambda _: dict(value=secret)))
    plugin = CurrentMcpClient(config(expandTemplates=True, env=dict(TOKEN='${credential:TOKEN}')))
    try:
        await ctx.plugin(plugin)
        result = await invoke(ctx, 'match', dict(field='bad'))
        assert result.is_error and not peer.calls
        assert '[redacted]' in result.error['message'] and secret not in str(result.error)
    finally:
        await ctx.fiber.dispose()


@pytest.mark.asyncio
async def test_external_validator_requires_json_objects_and_explicit_results():
    ctx = Context()
    registry = ToolsService(ctx, contract_version=4)
    seen = []

    async def incomplete(schema, args):
        seen.append(args)

    definition = dict(name='external', parameters=object_schema({}), validateInput=incomplete,
                      output=dict(schema={}, render=lambda *_: []), execute=lambda *_: pytest.fail('executed'))
    try:
        with pytest.raises(TypeError, match='object parameters'):
            registry.register(dict(definition, parameters=dict(type='array')))
        registry.register(definition)
        tool = registry.get('external')
        for value in ([], None, dict(bad=object())):
            with pytest.raises(ToolArgsError):
                await tool.execute(value, None)
        assert not seen
        with pytest.raises(TypeError, match='list of violations'):
            await tool.execute({}, None)
        assert seen == [{}]
    finally:
        await ctx.fiber.dispose()


@pytest.mark.asyncio
@pytest.mark.parametrize('native_signal', [True, False])
async def test_external_validation_preserves_cancellation_before_dispatch(native_signal):
    ctx = Context()
    registry = ToolsService(ctx, contract_version=4)
    controller = AbortController()
    signal = controller.signal if native_signal else asyncio.Event()
    reason = RuntimeError('cancel validation')

    async def validate(schema, args):
        await asyncio.sleep(0)
        if native_signal:
            controller.abort(reason)
        else:
            signal.set()
        return []

    try:
        registry.register(dict(name='external', parameters=object_schema({}), validateInput=validate,
                               output=dict(schema={}, render=lambda *_: []), execute=lambda *_: pytest.fail('executed')))
        with pytest.raises(RuntimeError) as caught:
            await registry.get('external').execute({}, SimpleNamespace(signal=signal))
        if native_signal:
            assert caught.value is reason
        else:
            assert str(caught.value) == 'operation aborted'
    finally:
        await ctx.fiber.dispose()


@pytest.mark.asyncio
async def test_shared_bridge_accepts_extended_input_without_widening_other_schemas():
    schema = object_schema(dict(values=dict(type='array', minItems=1, items=dict(anyOf=[
        dict(type='string', minLength=2), dict(type='integer')]))))
    peer = SchemaPeer([dict(name='external', inputSchema=schema)])
    ctx = Context()
    ctx.set_service('tools', ToolsService(ctx))
    try:
        with pytest.raises(JsonSchemaError):
            assert_supported_json_schema(schema)
        output = dict(schema={}, render=lambda *_: [])
        with pytest.raises(JsonSchemaError):
            ctx.tools.register(dict(name='local', parameters=schema, output=output, execute=lambda *_: {}))
        with pytest.raises(JsonSchemaError):
            ctx.tools.register(dict(name='local', parameters={}, output=dict(output, schema=schema), execute=lambda *_: {}))
        active = await sync_tools(peer, ctx, dict(serverName='owned'), {})
        assert set(active) == {'mcp__owned__external'}
        assert (await invoke(ctx, 'external', dict(values=['x']))).is_error and not peer.calls
        assert not (await invoke(ctx, 'external', dict(values=['ok', 5]))).is_error
        assert len(peer.calls) == 1
    finally:
        await ctx.fiber.dispose()


@pytest.mark.asyncio
async def test_http_header_and_output_use_the_registered_definition_until_resync(tmp_path):
    http_peer.prepare(tmp_path)
    ctx = Context()
    ctx.set_service('tools', ToolsService(ctx, contract_version=4))
    plugin = CurrentMcpClient(dict(transport='streamable-http', url=http_peer.URL + '/modern-header-schema',
                                   serverName='owned', reconnect=dict(enabled=False)))
    try:
        await ctx.plugin(plugin)
        assert plugin.status.current()['state'] == 'connected'
        assert not ctx.tools.has_tool('mcp__owned__invalid')
        tool = ctx.tools.get('mcp__owned__probe')
        assert tool.parameters['properties']['trace']['x-mcp-header'] == 'Trace'
        assert (await invoke(ctx, 'probe', dict(trace=3))).is_error
        first = await invoke(ctx, 'probe', dict(trace='demo'))
        assert first.is_error and 'headers stale' in first.error['message']
        assert len([row for row in http_peer.records() if row['packet']['method'] == 'tools/call']) == 1

        # An independent SDK fetch changes its cache, not the active registration.
        sdk = plugin.connection.current.wire.client
        listing = await sdk.listTools(options=dict(cacheMode='refresh'))
        assert listing['tools'][0]['inputSchema']['properties']['trace']['x-mcp-header'] == 'Next'
        stale = await invoke(ctx, 'probe', dict(trace='demo'))
        assert stale.is_error and 'data/answer must be number' in stale.error['message']
        await sdk._notification(dict(method='notifications/tools/list_changed'))
        assert not (await invoke(ctx, 'probe', dict(trace='demo'))).is_error
        headers = [{k: v for k, v in row['headers'].items() if k.startswith('mcp-param-')}
                   for row in http_peer.records() if row['packet']['method'] == 'tools/call']
        assert headers == [{'mcp-param-trace': 'demo'}, {'mcp-param-trace': 'demo'}, {'mcp-param-next': 'demo'}]
    finally:
        await ctx.fiber.dispose()
        http_peer.stop_peer()


@pytest.mark.asyncio
async def test_abort_during_input_validation_prevents_remote_side_effects(monkeypatch):
    peer = SchemaPeer([dict(name='edit', inputSchema=object_schema({}))])
    monkeypatch.setattr('dsh.mcp.current.CurrentMcpConnection._create_transport', lambda _: peer)
    ctx = Context()
    ctx.set_service('tools', ToolsService(ctx, contract_version=4))
    plugin = CurrentMcpClient(config())
    controller = AbortController()
    entered, release = asyncio.Event(), asyncio.Event()

    async def held(operation):
        entered.set()
        await release.wait()
        return dict(compiled=True, valid=True)

    try:
        await ctx.plugin(plugin)
        worker = plugin.connection.current.wire.client.schema_validator()
        monkeypatch.setattr(worker, 'observe', held)
        task = asyncio.create_task(ctx.tools.execute(
            ToolExecutionInput('call', 'mcp__owned__edit', {}, signal=controller.signal)))
        await asyncio.wait_for(entered.wait(), 2)
        controller.abort()
        release.set()
        result = await task
        assert not peer.calls
        assert result.is_error and result.error['info']['code'] == 'ABORTED'
    finally:
        release.set()
        await ctx.fiber.dispose()


@pytest.mark.asyncio
async def test_validator_failure_is_not_sticky_for_other_tools(monkeypatch):
    worker = CurrentOutputValidator()
    operation = dict(kind='input', schema=object_schema({}), value={})
    try:
        assert (await worker.observe(operation))['valid']
        process = worker.process

        async def broken_read():
            raise OSError('lost response')

        with monkeypatch.context() as patch:
            patch.setattr(worker, '_read', broken_read)
            with pytest.raises(OSError, match='lost response'):
                await worker.observe(operation)
        assert process.returncode is not None
        assert (await worker.observe(dict(schema=dict(type='object'), value={})))['valid']
        assert worker.process is not process
        worker.process.kill()
        await asyncio.wait_for(worker.process.wait(), 2)
        assert (await worker.observe(operation))['valid']
    finally:
        await worker.close()


@pytest.mark.asyncio
async def test_input_cache_does_not_shadow_output_ids_or_property_names():
    worker = CurrentOutputValidator()
    # Keywords can also be arbitrary field names under "properties".
    fields = ('$schema', 'minimum', 'propertyNames', 'additionalProperties')
    args = {key: key for key in fields}
    schema = object_schema({key: dict(type='string') for key in fields})
    schema['$id'] = 'https://example.test/both'
    output = dict(schema, properties={key: dict(type='integer') for key in fields})
    try:
        assert (await worker.observe(dict(kind='input', schema=schema, value=args)))['valid']
        assert not (await worker.observe(dict(schema=output, value=args)))['valid']
        assert (await worker.observe(dict(schema=output, value=dict.fromkeys(fields, 1))))['valid']
        assert (await worker.observe(dict(kind='input', schema=schema, value=args)))['valid']
    finally:
        await worker.close()
