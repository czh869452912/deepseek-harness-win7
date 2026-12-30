import pytest
import pytest_asyncio
from dsh.cordis.context import Context
from dsh.core.session import SessionStore
from dsh.core.tools import ToolsService
from dsh.core.system_prompt import SystemPrompt
from dsh.interaction.tool_ask_user import ToolAskUserPlugin
from dsh.interaction.user_questions import UserQuestionsPlugin
from dsh.plan.plan_mode import (
    PlanModePlugin,
    PlanModeController,
    fold_plan_mode,
    DEFAULT_PLAN_GUIDANCE,
    APPROVE_LABEL,
)


from dsh.core.agent import Agent, AgentPlugin


@pytest_asyncio.fixture
async def plan_ctx():
    ctx = Context()
    SystemPrompt(ctx)
    tools = ToolsService(ctx)
    ctx.set_service("tools", tools)
    sessions = SessionStore(ctx)
    ctx.set_service("sessions", sessions)
    session = sessions.create("test-plan-session")
    AgentPlugin().apply(ctx)
    agent = Agent(session=session, ctx=ctx, agent_id="test-plan-session")
    ctx.get("agents").enter(agent)

    UserQuestionsPlugin().apply(ctx)
    ctx.on('user-questions/request', lambda request, next_fn=None: {
        'answers': [{'id': question['id'], 'selected': [APPROVE_LABEL]} for question in request['questions']]})
    try:
        await ctx.plugin(ToolAskUserPlugin)
        await ctx.plugin(PlanModePlugin, config={"section": DEFAULT_PLAN_GUIDANCE})
        yield ctx
    finally:
        await ctx.fiber.dispose()


def test_fold_plan_mode(plan_ctx):
    session = plan_ctx.get("sessions").get("test-plan-session")
    assert fold_plan_mode(session.events) is False

    session.append("plan/mode", {"active": True})
    assert fold_plan_mode(session.events) is True

    session.append("plan/mode", {"active": False})
    assert fold_plan_mode(session.events) is False


@pytest.mark.asyncio
async def test_plan_mode_prompt_assembly(plan_ctx):
    controller: PlanModeController = plan_ctx.get("planMode")
    agent = plan_ctx.get("agents").get("test-plan-session")
    assembly = await plan_ctx.get('systemPrompt').assemble(dict(agent=agent, scope=agent))
    assert next(section['text'] for section in assembly['sections'] if section['name'] == 'plan:policy') == ''

    # Active: guidance is injected
    controller.set(agent, True)
    assert controller.is_active(agent) is True
    assembly = await plan_ctx.get('systemPrompt').assemble(dict(agent=agent, scope=agent))
    assert next(section['text'] for section in assembly['sections'] if section['name'] == 'plan:policy') == DEFAULT_PLAN_GUIDANCE

    controller.set(agent, False)
    assembly = await plan_ctx.get('systemPrompt').assemble(dict(agent=agent, scope=agent))
    assert next(section['text'] for section in assembly['sections'] if section['name'] == 'plan:policy') == ''


@pytest.mark.asyncio
async def test_exit_plan_mode_validation(plan_ctx):
    tools = plan_ctx.get("tools")
    controller: PlanModeController = plan_ctx.get("planMode")
    agent = plan_ctx.get("agents").get("test-plan-session")

    # 1. Calling exit_plan_mode while not active should fail
    res1 = await tools.execute({
        "name": "exit_plan_mode",
        "arguments": {"plan": "# Test Plan\nDetails..."},
        "agent": agent,
    })
    assert res1.is_error is True
    assert "only available in plan mode" in res1.content[0]["text"]

    # 2. Activate plan mode
    controller.set(agent, True)

    # 3. Invalid plan format (no # heading) should fail
    res2 = await tools.execute({
        "name": "exit_plan_mode",
        "arguments": {"plan": "This is not a markdown heading plan"},
        "agent": agent,
    })
    assert res2.is_error is True
    assert "requires a non-empty markdown plan starting with a # heading" in res2.content[0]["text"]

    # 4. Valid plan format should succeed
    res3 = await tools.execute({
        "name": "exit_plan_mode",
        "arguments": {"plan": "# Architecture Refactor Plan\n1. Inspect modules\n2. Refactor"},
        "agent": agent,
    })
    assert res3.is_error is False
    assert "approved" in res3.content[0]["text"].lower()
    assert controller.is_active(agent) is False
    assert controller.get(agent) == dict(active=True, pending=False)
    await plan_ctx.waterfall('agent/pre-step', dict(agent=agent), lambda: dict(kind='enter', messages=[]))
    assert controller.get(agent) == dict(active=False)
