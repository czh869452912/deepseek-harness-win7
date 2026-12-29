"""Persist notices produced by the active v4 plugins and reopen the session."""
import asyncio
import json
from types import SimpleNamespace

import pytest

from dsh.core.abort import NEVER_ABORTED
from dsh.extensions.cordis_manager_current import CurrentNativeCordisManager
from dsh.extensions.host_runner_current import CurrentDynamicCordisRunner
from dsh.extensions.inspect_providers_current import CurrentCordisInspectProviders
from dsh.goal.current import CurrentGoalService, CurrentToolGoal
from dsh.guard.repeat_tool_reminder import GENTLE_REMINDER, RepeatToolReminderPlugin
from dsh.llm.message import create_user_message
from dsh.plan.plan_mode import PlanModePlugin
from dsh.session.cold_read import readColdSessionLog
from dsh.subagent.messages import create_settlement_message
from dsh.subagent.tools_control import SubagentControlTools
from scripts.oracles.generate_agent_machine_current_cases import response
from scripts.rc022_subagent_fixture import setup


def tool_call(identity, name, args):
    arguments = json.dumps(args)
    block = dict(type='tool-call', id=identity, name=name, arguments=arguments)
    return [
        dict(type='block-start', index=0, blockType='tool-call'),
        dict(type='tool-call-delta', index=0, id=identity, name=name, argumentsDelta=arguments),
        dict(type='block-end', index=0, block=block),
        dict(type='finish', reason=dict(kind='tool-calls')),
    ]


async def start(ctx):
    return await ctx.agents.create(dict(sessionId='owner', agentOptions=dict(provider='script', model='model')))


async def turn(agent, text, **source):
    agent.followup(create_user_message(dict(content=[dict(type='text', text=text)],
                                           source=source or dict(kind='user'))))
    await asyncio.wait_for(agent.whenIdle(), 5)
    end = agent.session.events[-1]
    assert end['type'] == 'turn/end' and end['data']['reason']['kind'] == 'completed', end


async def cold_events(ctx, handle):
    await ctx.sessions.flush(handle.agent.session)
    await handle.dispose()
    log = await readColdSessionLog(ctx.sessionPersistence, 'owner')
    assert log['header']['version'] == 4
    return log['events']


def messages(events, kind):
    return [e['data'] for e in events if e['type'] == 'user/message' and e['data']['source']['kind'] == kind]


@pytest.mark.asyncio
async def test_v4_repeated_wait_persists_reminder_and_all_child_results(tmp_path):
    children = ['a', 'b', 'c']
    script = [tool_call(child, 'wait_agent', {}) for child in children] + [response()]
    ctx = (await setup(tmp_path, script)).ctx

    async def deliver_result(execution, next_fn):
        child = execution.callId
        terminal = dict(stopReason='completed', output=[dict(type='text', text='review ' + child)])
        notice = create_settlement_message(child, child, terminal)
        asyncio.get_running_loop().call_soon(execution.agent.inject, notice)
        return await next_fn()

    try:
        await ctx.plugin(SubagentControlTools)
        await ctx.plugin(RepeatToolReminderPlugin)
        ctx.on('tools/pre-execute', deliver_result)
        handle = await start(ctx)
        await turn(handle.agent, 'review')
        events = await cold_events(ctx, handle)
        results = [e['data']['message'] for e in events if e['type'] == 'tool/result']
        assert [json.loads(result['content'][0]['text']) for result in results] == [dict(timedOut=False)] * 3
        reviews = messages(events, 'subagent-settled')
        assert [m['content'][-1]['text'] for m in reviews] == ['review ' + child for child in children]
        reminder, = messages(events, 'repeat-tool-reminder')
        assert reminder['source'] == dict(kind='repeat-tool-reminder', form='notice', summary='wait_agent × 3')
        assert reminder['content'][0]['text'] == GENTLE_REMINDER
        assert events[-1]['type'] == 'turn/end' and events[-1]['data']['reason']['kind'] == 'completed'
    finally:
        await ctx.fiber.dispose()


@pytest.mark.asyncio
async def test_plan_mode_changes_after_first_request(tmp_path):
    ctx = (await setup(tmp_path, [response() for _ in range(3)])).ctx
    try:
        await ctx.plugin(PlanModePlugin, dict(section='Plan first'))
        handle = await start(ctx)
        await turn(handle.agent, 'start')
        for target in (True, False):
            assert ctx.planMode.set(handle.agent, target) == 'committed'
            await turn(handle.agent, 'continue')
        notes = messages(await cold_events(ctx, handle), 'plan-mode')
        assert [m['source']['summary'] for m in notes] == [
            'The user switched this session to plan mode.',
            'The user switched this session back to the default mode.',
        ]
        assert all(m['source']['form'] == 'notice' for m in notes)
    finally:
        await ctx.fiber.dispose()


@pytest.mark.asyncio
@pytest.mark.parametrize('action', ['complete', 'blocked'])
async def test_automatic_goal_round_wrapup(tmp_path, action):
    call = []
    ctx = (await setup(tmp_path, [call, response()])).ctx
    try:
        await ctx.plugin(CurrentGoalService)
        await ctx.plugin(CurrentToolGoal, dict(blockedAfterConsecutiveRounds=1))
        handle = await start(ctx)
        goal = ctx.goals.create(handle.agent, dict(objective='review'))
        args = dict(goal_id=goal['id'], revision=goal['revision'], action=action)
        if action == 'blocked':
            args['blocked_reason'] = 'missing input'
        call.extend(tool_call('update', 'update_goal', args))
        await turn(handle.agent, 'continue', kind='goal', goalId=goal['id'], revision=goal['revision'], round=1)
        assert ctx.goals.get(handle.agent)['phase'] == action
        note, = messages(await cold_events(ctx, handle), 'tool-goal')
        assert note['source'] == dict(kind='tool-goal', form='notice', summary=action + ': review')
    finally:
        await ctx.fiber.dispose()


@pytest.mark.asyncio
async def test_native_creative_available_and_missing_plugin_references(tmp_path):
    ctx = (await setup(tmp_path, [response()])).ctx
    try:
        for plugin in (CurrentDynamicCordisRunner, CurrentCordisInspectProviders, CurrentNativeCordisManager):
            await ctx.plugin(plugin)
        handle = await start(ctx)
        agent = handle.agent
        tool = ctx.tools.get('cordis_define', agent)
        defined = await tool.handler(dict(plugin=dict(kind='new', idPrefix='demo'), name='Demo', purpose='test',
                                          code=dict(host='def plugin(ctx):\n    pass\n')),
                                     SimpleNamespace(agent=agent, signal=NEVER_ABORTED))
        await turn(agent, '@' + defined['pluginId'] + ' @absent-1')
        available, missing = messages(await cold_events(ctx, handle), 'tool-cordis')
        assert 'Use Package ' + defined['packageId'] in available['content'][0]['text']
        assert 'unavailable' in missing['content'][0]['text']
        assert all(m['source'] == dict(kind='tool-cordis', form='instructions') for m in (available, missing))
    finally:
        await ctx.fiber.dispose()
