"""Synthetic turn 142 through the canonical Web or Desktop Host (isolated tests only)."""

import asyncio
import json
import os
import sys
import time
from pathlib import Path

from dsh.boot.profile import init_profile, PROFILE_TEMPLATES
from dsh.boot.profile_boot import run_profile


class Replay:
    def __init__(self, ctx, out):
        self.ctx = ctx
        self.out = out

    async def list_models(self, provider):
        return [{"provider": provider, "id": "paced", "name": "Paced Replay"}]

    async def resolve_model(self, provider, model, signal=None):
        return {
            "provider": provider,
            "id": model,
            "name": "Paced Replay",
            "contextWindow": 64000,
            "maxOutputTokens": 4096,
        }

    async def prepare_call(self, provider, model, signal):
        return {"model": await self.resolve_model(provider, model), "stream": self.stream}

    async def stream(self, request):
        boundary = self.ctx.agents.turnBoundaryOf(self.ctx.sessions.get("audit-seeded"))
        if boundary["lastTurn"] != 142:
            raise RuntimeError("Expected the first live turn to be 142")
        yield {"type": "block-start", "index": 0, "blockType": "text"}
        parts = []
        start = time.monotonic()
        with (self.out / "sent.jsonl").open("x", encoding="utf-8") as log:
            for index in range(760):
                part = "\n\nSTREAM-%03d  **Fixed** replay row with inline `code` and text." % index
                parts.append(part)
                print(json.dumps([142, index, time.monotonic() - start]), file=log, flush=True)
                yield {"type": "text-delta", "index": 0, "text": part}
                await asyncio.sleep(0.1)
        yield {"type": "block-end", "index": 0, "block": {"type": "text", "text": "".join(parts)}}
        yield {"type": "finish", "reason": {"kind": "stop"}}


def history(ctx, sid):
    # Detached preparation lets the agent and all projections see the same seed.
    from dsh.core.session.current_session import CurrentSession

    session = CurrentSession.create(
        sid, format_version=ctx.sessions.format_version, projections=ctx.sessions.messageProjections
    )
    for turn in range(1, 142):
        session.append("turn/start", {"turn": turn})
        session.append_user_message("Synthetic history %03d" % turn, message_id="historical-user-%d" % turn)
        session.append("step/start", {"turn": turn, "step": 1})
        if turn == 141:
            session.append(
                "request/context",
                {
                    "turn": turn,
                    "step": 1,
                    "provider": "fixture",
                    "model": "test-model",
                    "contextWindow": 8192,
                },
            )
        text = "Audit assistant reply" if turn == 141 else "Synthetic response %03d" % turn
        session.append_assistant_message(
            {
                "id": "historical-reply-%d" % turn,
                "role": "assistant",
                "content": [{"type": "text", "text": text}],
                "source": {"kind": "model", "provider": "fixture", "model": "test-model"},
            },
            turn=turn,
            step=1,
            stream=[],
        )
        session.append("step/end", {"turn": turn, "step": 1})
        session.append("turn/end", {"turn": turn, "reason": {"kind": "completed"}})
    return session.snapshot_events()


async def seed(ctx, out):
    workspace = out / "workspace"
    workspace.mkdir()
    ctx.llm.register_adapter(["replay-fixture"], Replay(ctx, out))
    await ctx.agentDefaultModel.save_selection({"provider": "replay-fixture", "model": "paced"})
    await ctx.workspaceController.create({"path": str(workspace)})
    project = ctx.workspaces.list()[0]
    sid = "audit-seeded"
    api = ctx.sessionController.agents
    composition = await api.composeAgent("standard")
    await ctx.agents.create(
        {
            "sessionId": sid,
            "agentOptions": api.agent_options(),
            "meta": {"cwd": str(workspace), "agentPreset": composition["agentPreset"]},
            "setup": composition["setup"],
            "seed": history(ctx, sid),
            "inheritedEventCount": 0,
        }
    )
    await ctx.workspaceRegistry.get(project.id).attachSession(sid)
    await ctx.sessionController.rename({"sessionId": sid, "title": "Audit session"})
    await ctx.sessionController.create(
        {"sessionId": "audit-second", "workspaceId": project.id, "agentPreset": "standard"}
    )
    await ctx.sessionController.rename({"sessionId": "audit-second", "title": "Second session"})
    agent = ctx.agents.get(sid)
    state = [agent.phase["lastTurn"], ctx.agents.turnBoundaryOf(agent.session)["lastTurn"]]
    if agent.phase["kind"] != "idle" or state != [141, 141]:
        raise RuntimeError("Unexpected agent and session boundaries {!r}".format(state))
    (out / "state.json").write_text(json.dumps(state), encoding="utf-8")


async def web(out):
    home = out / "home"
    os.environ.update(DSH_HOME=str(home), DSH_TELEMETRY_MODE="DISABLED")
    init_profile(
        str(home / "profiles/web"),
        PROFILE_TEMPLATES["web"]["bundles"] + ["@deepseek-ai/dsh-experimental-plugin-market-bundle"],
    )
    runtime = await run_profile(
        {"profile": "web", "dshHome": str(home), "args": ["--no-open", "--port", "0"], "waitForExit": False}
    )
    ready = out / "ready.json"
    try:
        ctx = runtime["ctx"]
        await seed(ctx, out)
        url = ctx.connection.authenticated_url("http://127.0.0.1:%d" % ctx.webServer.port)
        tmp = out / "ready.tmp"
        tmp.write_text(json.dumps({"url": url}), encoding="utf-8")
        tmp.replace(ready)
        while not (out / "stop").exists():
            await asyncio.sleep(0.2)
    finally:
        ready.unlink(missing_ok=True)
        runtime["shutdown"].shutdown(0)
        await asyncio.wait_for(runtime["shutdown"].wait(), 30)


def desktop(out):
    from dsh.host.desktop import process

    launch = process.run_desktop_host

    async def start(profile_dir):
        runtime = await launch(profile_dir)
        try:
            await seed(runtime.ctx, out)
            return runtime
        except BaseException:
            await runtime.close()
            raise

    process.run_desktop_host = start
    process.main()


if __name__ == "__main__":
    if sys.argv[1] == "--profile-dir":
        desktop(Path(os.environ["DSH_ISSUE23_WORK"]))
    else:
        asyncio.run(web(Path(sys.argv[1]).resolve()))
