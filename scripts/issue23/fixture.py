"""Synthetic turns through the canonical Web or Desktop Host (isolated tests only)."""

import asyncio
import json
import os
import sys
import time
import traceback
from pathlib import Path

if not __package__:
    # Both Web and Electron start this file in a separate Python process.
    base = Path(__file__).resolve().parent
    sys.path.insert(0, str(base))
    if base.name == "issue23" and base.parent.name == "scripts":
        sys.path.insert(0, str(base.parent.parent))

from dsh.boot.profile import init_profile, PROFILE_TEMPLATES
from dsh.boot.profile_boot import run_profile


class Replay:
    def __init__(self, ctx, out, mixed=None):
        self.ctx = ctx
        self.out = out
        self.mixed = mixed

    async def list_models(self, provider):
        return [{"provider": provider, "id": "paced", "name": "Paced Replay"}]

    async def resolve_model(self, provider, model, signal=None):
        return {
            "provider": provider,
            "id": model,
            "name": "Paced Replay",
            "contextWindow": 1500000 if self.mixed else 64000,
            "maxOutputTokens": 4096,
        }

    async def prepare_call(self, provider, model, signal):
        return {"model": await self.resolve_model(provider, model),
                "stream": self.mixed.stream if self.mixed else self.stream}

    async def stream(self, request):
        if (self.out / "overlays").exists():
            async for event in self.review(request["signal"]):
                yield event
            return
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

    async def review(self, signal):
        """Keep the three children active until the driver finishes measuring."""
        yield dict(type="block-start", index=0, blockType="text")
        parts = []
        while not (self.out / "finish").exists() and not (self.out / "stop").exists():
            signal.throwIfAborted()
            part = "Checked %d. " % len(parts)
            parts.append(part)
            yield dict(type="text-delta", index=0, text=part)
            await asyncio.sleep(0.1)
        yield dict(type="block-end", index=0, block=dict(type="text", text="".join(parts)))
        yield dict(type="finish", reason=dict(kind="stop"))


async def exercise_overlays(ctx, out):
    """Use the real registries and Remote projections, with no shell or network requests."""
    from dsh.core.abort import NEVER_ABORTED

    receipts = []
    done = asyncio.get_running_loop().create_future()
    try:
        while not (out / "spawn").exists():
            if (out / "stop").exists():
                return
            await asyncio.sleep(0.1)
        parent = ctx.agents.get("audit-seeded")
        for name in ("alice", "bravo", "charlie"):
            receipts.append(await ctx.subagents.startActivation(dict(
                provider="spawn", parent=parent, name=name, childId=name, label="Review " + name,
                prompt=[dict(type="text", text="Inspect")], signal=NEVER_ABORTED, delivery="caller",
                agentOptions=dict(provider="replay-fixture", model="paced"),
            )))
        job = ctx.jobs.start(dict(
            kind="test", label="Overlay fixture", owner=parent.id,
            run=lambda _: dict(done=done, cancel=lambda _: done.cancel()),
        ))
        while not (out / "finish").exists():
            if (out / "stop").exists():
                return
            await asyncio.sleep(0.1)
        done.set_result(dict(status="completed"))
        results = await asyncio.gather(*(receipt["result"] for receipt in receipts))
        status = await ctx.jobs.wait(job, 5000, parent.id)
        summary = dict(children=[item["stopReason"] for item in results], job=status["status"])
        tmp = out / "finished.tmp"
        tmp.write_text(json.dumps(summary), encoding="utf-8")
        tmp.replace(out / "finished.json")
    except Exception:
        (out / "overlay-error.txt").write_text(traceback.format_exc(), encoding="utf-8")
    finally:
        if not done.done():
            done.set_result(dict(status="killed"))
        for receipt in receipts:
            await receipt["dispose"]()


def tool_and_steering(session, turn):
    args = json.dumps({"path": "audit.txt"})
    call = dict(type="tool-call", id="sample", name="read", arguments=args)
    session.append_assistant_message(
        dict(id="history-tool", role="assistant", content=[call],
             source=dict(kind="model", provider="fixture", model="test-model")),
        turn=turn, step=1, stream=[],
    )
    session.append("tool/call", dict(turn=turn, step=1, callId="sample", name="read", arguments=args))
    result = dict(id="fixture-result", role="tool", toolCallId="sample", isError=False,
                  source=dict(kind="tool", callId="sample"),
                  content=[dict(type="text", text="issue23 sample details")])
    session.append("tool/result", dict(turn=turn, step=1, toolCallId="sample", name="read", message=result),
                   surface_op="append")
    session.append("step/end", {"turn": turn, "step": 1})
    session.append("step/start", {"turn": turn, "step": 2})
    msg = dict(id="audit-steer", role="user", source=dict(kind="user"),
               content=[dict(type="text", text="Check details")])
    for inserted, removed in [([msg], 0), ([], 1)]:
        session.append("agent/inbox/spliced", dict(target="next-step", start=0,
                                                  inserted=inserted, removedCount=removed))
    session.append_user_message("Check details", message_id=msg["id"])


def history(ctx, sid, interactions=False):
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
        step = 1
        if interactions and turn == 140:
            tool_and_steering(session, turn)
            step = 2
        text = "Audit assistant reply" if turn == 141 else "Synthetic response %03d" % turn
        session.append_assistant_message(
            {
                "id": "historical-reply-%d" % turn,
                "role": "assistant",
                "content": [{"type": "text", "text": text}],
                "source": {"kind": "model", "provider": "fixture", "model": "test-model"},
            },
            turn=turn,
            step=step,
            stream=[],
        )
        session.append("step/end", {"turn": turn, "step": step})
        session.append("turn/end", {"turn": turn, "reason": {"kind": "completed"}})
    return session.snapshot_events()


async def seed(ctx, out):
    workspace = out / "workspace"
    workspace.mkdir()
    mixed = None
    turns = 141
    if (out / "scroll-mode").exists():
        if __package__:
            from .mixed import MixedTurn, TURNS, history as mixed_history
        else:
            from mixed import MixedTurn, TURNS, history as mixed_history
        turns = TURNS
        mixed = MixedTurn(out)
        # Keep change recording inside the fresh fixture, even in a checkout.
        os.environ["GIT_CEILING_DIRECTORIES"] = str(workspace.parent.resolve())
        (workspace / "report.md").write_text("# Sample report\n\n" + "Test content.\n" * 80, encoding="utf-8")
    ctx.llm.register_adapter(["replay-fixture"], Replay(ctx, out, mixed))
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
            "seed": mixed_history(ctx, sid) if mixed else history(ctx, sid, (out / "interactions").exists()),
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
    if agent.phase["kind"] != "idle" or state != [turns, turns]:
        raise RuntimeError("Unexpected agent and session boundaries {!r}".format(state))
    (out / "state.json").write_text(json.dumps(state), encoding="utf-8")
    if mixed:
        task = asyncio.create_task(mixed.run(agent))
        ctx.effect(lambda: task.cancel)
    if (out / "overlays").exists():
        task = asyncio.create_task(exercise_overlays(ctx, out))
        ctx.effect(lambda: task.cancel)


async def toggle_market(ctx, out):
    for action in ("disable", "enable"):
        while not (out / action).exists():
            if (out / "stop").exists():
                return
            await asyncio.sleep(0.1)
        entry = next(row for row in ctx.loader.entries()
                     if row.options["name"] == "@deepseek-ai/dsh-client-ui-plugin-market")
        await entry.update({"disabled": action == "disable"}, force=True)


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
        if (out / "interactions").exists():
            await toggle_market(ctx, out)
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
        if (out / "interactions").exists():
            init_profile(str(profile_dir), ["@deepseek-ai/dsh-base", "@deepseek-ai/dsh-web-app",
                                           "@deepseek-ai/dsh-experimental-plugin-market-bundle"])
        runtime = await launch(profile_dir)
        try:
            await seed(runtime.ctx, out)
            if (out / "interactions").exists():
                task = asyncio.create_task(toggle_market(runtime.ctx, out))
                runtime.ctx.effect(lambda: task.cancel)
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
