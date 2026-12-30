"""The benchmark must reject partial observations before computing tails."""

import asyncio
import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts.issue23.fixture import exercise_overlays, history
from scripts.issue23.mixed import LIVE_CALLS, TURNS, MixedTurn, history as mixed_history
from scripts.issue23.overlays import caption_matches, check_snapshot
from scripts.issue23.replay import configure_viewport, parse_args
from scripts.issue23.report import stats, summarize, validate
from scripts.issue23.scroll import check_scroll


def test_interaction_history_is_opt_in_and_preserves_turn_boundary():
    ctx = SimpleNamespace(sessions=SimpleNamespace(format_version=3, messageProjections=[]))
    plain = history(ctx, "a")
    expanded = history(ctx, "b", interactions=True)
    for rows in (plain, expanded):
        assert [e["data"]["turn"] for e in rows if e["type"] == "turn/end"] == list(range(1, 142))
    assert not any(e["type"] in ("tool/call", "agent/inbox/spliced") for e in plain)
    call, = [e["data"] for e in expanded if e["type"] == "tool/call"]
    assert json.loads(call["arguments"]) == {"path": "audit.txt"}
    insert, claim = [e["data"] for e in expanded if e["type"] == "agent/inbox/spliced"]
    assert insert["target"] == claim["target"] == "next-step"
    assert claim["removedCount"] == 1
    assert insert["inserted"][0]["id"] == [e["data"]["id"] for e in expanded if e["type"] == "user/message"][-2]


def test_scroll_history_uses_mixed_steps_and_paired_calls():
    ctx = SimpleNamespace(sessions=SimpleNamespace(format_version=4, messageProjections=[]))
    events = mixed_history(ctx, "audit")

    def rows(kind):
        return [e["data"] for e in events if e["type"] == kind]

    assert [r["turn"] for r in rows("turn/end")] == [1, 2, 3, 4, 5]
    assert rows("step/start") == rows("step/end") == [
        dict(turn=t, step=i) for t in range(1, 6) for i in range(1, 65)]
    messages = [r["message"] for r in rows("assistant/message")]
    assert len(messages) == 320 and all(m["source"]["kind"] == "model" for m in messages)
    assert all(m["content"][0]["type"] == "reasoning" for m in messages)
    assert any({p["type"] for p in m["content"]} == {"reasoning", "text", "tool-call"} for m in messages)
    emitted = [p["id"] for m in messages for p in m["content"] if p["type"] == "tool-call"]
    assert len(emitted) == len(set(emitted)) == 390
    assert emitted == [r["callId"] for r in rows("tool/call")]
    assert emitted == [r["message"]["toolCallId"] for r in rows("tool/result")]
    assert all(r["message"]["source"] == dict(kind="tool", callId=r["toolCallId"]) for r in rows("tool/result"))


def test_workspace_scroll_uses_the_large_python_edit_once(tmp_path):
    (tmp_path / "scroll-mode").write_text("workspace", encoding="utf-8")
    fixture = MixedTurn(tmp_path)
    assert not fixture.combined and fixture.count == 1
    fixture.step = 1
    name, args = fixture.tool()
    assert name == "write" and args["file_path"] == "audit_1.py"
    assert len(args["content"].splitlines()) == 1400


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["combined", "control"])
async def test_combined_scroll_keeps_review_and_live_receipts_separate(tmp_path, mode):
    (tmp_path / "scroll-mode").write_text(mode, encoding="utf-8")
    fixture = MixedTurn(tmp_path)
    events = []
    turns = []

    def followup(message):
        turns.append(fixture.mode)
        assert fixture.step == 0

    async def finish():
        turn = TURNS + len(turns)
        for step in range(1, fixture.count + 1):
            fixture.step = step
            name, args = fixture.tool()
            if len(turns) == 1:
                assert name == "write" and len(args["content"].splitlines()) == 1400
                events.append(dict(type="workspace/changes", data=dict(turn=turn)))
            else:
                assert name == "read" and args["file_path"] == "report.md"
            events.append(dict(type="tool/result", data=dict(turn=turn, message={"isError": False})))
        events.append(dict(type="turn/end", data=dict(turn=turn, reason=dict(kind="completed"))))

    agent = SimpleNamespace(followup=followup, whenIdle=finish, session=SimpleNamespace(events=events))
    (tmp_path / "begin").touch()
    (tmp_path / "begin-live").touch()
    await fixture.run(agent)
    assert not (tmp_path / "turn-error.txt").exists()
    assert turns == ["large", "live"]
    for path, n, calls, changes in (("turn.json", 1, 1, 1), ("live-turn.json", 2, LIVE_CALLS, 0)):
        receipt = json.loads((tmp_path / path).read_text(encoding="utf-8"))
        assert receipt["last"]["data"]["turn"] == TURNS + n
        assert (receipt["calls"], receipt["changes"], receipt["errors"]) == (calls, changes, 0)


@pytest.mark.parametrize("name", ["dwell", "away", "inside", "closed", "step80"])
def test_scroll_rejects_wrong_recipient_and_no_movement(name):
    target = "preview" if name == "inside" else "chat"
    other = "chat" if name == "inside" else "preview"
    sample = {"wheel": {target: 100, other: 0, "other": 0},
              "span": {target: 2700, other: 0}, "after": {"errors": 0}, "mounted": name != "dwell"}
    check_scroll(name, sample)
    if name == "dwell":
        with pytest.raises(RuntimeError, match="mounted"):
            check_scroll(name, dict(sample, mounted=True))
    sample["wheel"][other] = 98
    sample["wheel"][target] = 2
    with pytest.raises(RuntimeError, match="captured|Wheel left"):
        check_scroll(name, sample)
    sample["wheel"] = {target: 100, other: 0, "other": 0}
    sample["span"][target] = 110
    with pytest.raises(RuntimeError, match="movement"):
        check_scroll(name, sample)
    sample["span"][target] = 2700
    sample["after"]["errors"] = 1
    with pytest.raises(RuntimeError, match="Page error"):
        check_scroll(name, sample)


def observation(name="a"):
    state = {
        "screen": [1280, 800],
        "state": "visible",
        "protocol": "http:",
        "rows": 100,
        "errors": 0,
        "scroll": [90, 100, 10],
        "anchor": {"documentQueries": 0, "error": None},
        "color": {"scopeQueries": 0, "styleScans": 0, "fullScans": 0, "errors": []},
    }
    event = {"queue": 1, "first": 2, "raf": 3, "RecalcStyleDuration": 0.5}
    menu = {**event, "rect": {"left": 10, "right": 20, "top": 30, "bottom": 40}, "local": True}
    return {
        "run": name,
        "mode": "web",
        "version": {"product": "Chrome/108.0.5359.0"},
        "page": "default",
        "platform": "Win7",
        "python": "3.8.10",
        "isolated_vm": True,
        "adapter": "a" * 64,
        "turn": [141, 141],
        "before": state,
        "after": state,
        "scrolled": {"scroll": [80, 100, 10]},
        "firstBlock": 1,
        "sent": [[142, i, i / 10] for i in range(760)],
        "blocks": [f"STREAM-{i:03d}" for i in range(760)],
        "samples": [
            {
                "index": i,
                "block": i * 10 + 10,
                "end": i * 10 + 12,
                "input": {**event, "raf": i + 3},
                "menu": menu,
            }
            for i in range(72)
        ],
    }


def test_pool_raw_observations_and_separate_versions():
    a, b, c = observation(), observation("b"), observation("c")
    b["samples"][-1]["input"]["raf"] = 200
    c["adapter"] = "b" * 64
    pooled, other = summarize([a, b, c])
    assert pooled["pooled"]["input"]["raf"] == {"n": 144, "median": 38.5, "p95": 71, "p99": 74, "max": 200}
    assert pooled["pooled"]["input"]["worst"] == {"run": "b", "sample": 71, "block": 720}
    assert other["pooled"]["input"]["raf"]["p99"] is None
    assert pooled["segments"][2]["input"]["raf"]["n"] == 48
    assert stats(range(1, 101))["p99"] == 99
    with pytest.raises(ValueError, match="duplicate"):
        summarize([a, a])


@pytest.mark.parametrize(
    "change",
    [
        lambda r: r.update(turn=[0, 141]),
        lambda r: r.update(firstBlock=10),
        lambda r: r["sent"][0].__setitem__(0, 1),
        lambda r: r["sent"].pop(),
        lambda r: r["blocks"].reverse(),
        lambda r: r["samples"].pop(),
        lambda r: r["samples"][-1].update(end=759),
        lambda r: r["samples"][1]["input"].update(raf=float("nan")),
        lambda r: r.update(page="full"),
        lambda r: r["after"].update(scroll=[0, 100, 10]),
        lambda r: r["before"].update(state="hidden"),
        lambda r: r.update(error="timeout"),
    ],
)
def test_ineligible_run(change):
    run = observation()
    change(run)
    with pytest.raises(ValueError):
        validate(run)


@pytest.mark.parametrize('mode,offscreen,overlays,scroll,waits', [
    ('desktop', False, True, None, True),
    ('desktop', False, False, 'workspace', True),
    ('desktop', True, True, None, False),
    ('desktop', False, False, None, False),
    ('web', False, True, None, False),
])
def test_replay_resizes_visible_desktop_only_after_native_caption(mode, offscreen, overlays, scroll, waits):
    args = SimpleNamespace(mode=mode, offscreen=offscreen, overlays=overlays, scroll=scroll)
    events = []

    def evaluate(script):
        assert 'windowControlsOverlay' in script and 'data-windows-titlebar' in script
        events.append('observe')
        return len(events) == 2

    def call(method, **params):
        assert method == 'Emulation.setDeviceMetricsOverride'
        assert params == dict(width=1280, height=800, deviceScaleFactor=1, mobile=False)
        events.append('resize')

    configure_viewport(args, evaluate, call)
    assert events == (['observe', 'observe', 'resize'] if waits else ['resize'])


def test_overlay_replay_is_opt_in_and_separate_from_stream_benchmark():
    args = parse_args(["web", "run"])
    assert not (args.overlays or args.offscreen or args.interactions or args.isolated_vm or args.scroll)
    assert args.browser is None
    web = parse_args(["web", "run", "--browser", "chrome.exe", "--overlays", "--offscreen", "--page", "full"])
    assert web.browser == Path("chrome.exe") and web.page == "full" and web.overlays and web.offscreen
    assert not web.isolated_vm
    desktop = parse_args(["desktop", "run", "--electron", "electron.exe", "--overlays", "--isolated-vm"])
    assert desktop.electron == Path("electron.exe") and desktop.overlays and not desktop.offscreen


@pytest.mark.parametrize("mode", ["live", "review", "large", "combined", "control", "workspace"])
def test_scroll_is_separate_from_overlay_and_stream_benchmarks(mode):
    args = parse_args(["desktop", "run", "--electron", "electron.exe", "--offscreen", "--scroll", mode,
                       "--page", "full"])
    assert args.scroll == mode and args.page == "full" and args.offscreen
    assert not args.overlays and not args.interactions


def test_standalone_replay_and_host_bootstrap_without_pythonpath(tmp_path):
    folder = Path(__file__).resolve().parents[1] / "scripts" / "issue23"
    python = [sys.executable, "-I", "-B"]
    result = subprocess.run(python + [str(folder / "replay.py"), "--help"], cwd=str(tmp_path),
                            capture_output=True, timeout=30, check=True)
    assert b"--overlays" in result.stdout and b"--scroll" in result.stdout
    # Load the actual child entry without starting the server.
    subprocess.run(python + ["-c", "import runpy, sys; runpy.run_path(sys.argv[1])", str(folder / "fixture.py")],
                   cwd=str(tmp_path), timeout=30, check=True)


@pytest.mark.parametrize("argv", [
    ["web", "run", "--offscreen"],
    ["web", "run", "--overlays", "--interactions"],
    ["web", "run", "--scroll", "large", "--overlays"],
    ["web", "run", "--scroll", "live", "--interactions"],
    ["desktop", "run", "--overlays"],
    ["desktop", "run", "--overlays", "--electron", "electron.exe", "--browser", "chrome.exe"],
])
def test_reject_incompatible_probe_options(argv):
    with pytest.raises(SystemExit) as exc:
        parse_args(argv)
    assert exc.value.code == 2


def test_caption_excludes_collapsed_controls_without_blocking_drag():
    state = dict(active=True, viewport=520, width=520, height=40, buttons=[[26, 20], [62, 20], [316, 20]],
                 holes=[[12, 6, 40, 34], [48, 6, 76, 34], [123, 4, 333, 36]])
    assert caption_matches(state)
    assert not caption_matches(dict(state, width=1280))
    assert not caption_matches(dict(state, active=False))
    assert not caption_matches(dict(state, buttons=[]))
    assert not caption_matches(dict(state, holes=[[0, 0, 520, 40]]))
    state["holes"][1] = [97, 6, 125, 34]
    assert not caption_matches(state)


def overlay_state(opened=False):
    state = observation()["before"]
    state["anchor"].update(active=False, targets=0, observers=0, localTarget=opened, documentQueries=1)
    state["color"].update(indexedScopes=True)
    return state


@pytest.mark.parametrize("change", [
    lambda s: s.update(state="hidden"),
    lambda s: s.update(screen=[800, 600]),
    lambda s: s.update(protocol="dsh-app:"),
    lambda s: s.update(errors=1),
    lambda s: s["anchor"].update(error="missing"),
    lambda s: s["anchor"].update(localTarget=True),
    lambda s: s["anchor"].update(active=True),
    lambda s: s["anchor"].update(targets=1),
    lambda s: s["anchor"].update(observers=1),
    lambda s: s["anchor"].update(documentQueries=2),
    lambda s: s["color"].update(indexedScopes=False),
    lambda s: s["color"].update(fullScans=1),
    lambda s: s["color"].update(errors=["style"]),
])
def test_overlay_replay_rejects_residual_work_and_invalid_samples(change):
    baseline = overlay_state()
    check_snapshot(overlay_state(True), baseline, True)
    after = overlay_state()
    check_snapshot(after, baseline, False)
    change(after)
    with pytest.raises(RuntimeError):
        check_snapshot(after, baseline, False)


@pytest.mark.asyncio
@pytest.mark.parametrize("fail", [False, True])
async def test_overlay_fixture_releases_activations_on_completion_or_partial_failure(tmp_path, fail):
    started, disposed, jobs = [], [], []
    parent = SimpleNamespace(id="audit-seeded")

    async def activate(options):
        assert options["parent"] is parent and options["delivery"] == "caller"
        name = options["name"]
        if fail and name == "charlie":
            raise RuntimeError("fixture activation failed")
        started.append(name)
        result = asyncio.get_running_loop().create_future()
        result.set_result(dict(stopReason="completed"))

        async def dispose():
            disposed.append(name)

        return dict(result=result, dispose=dispose)

    def start(options):
        assert options["owner"] == parent.id
        jobs.append(options["run"](None))
        return "job"

    async def wait(job, timeout, owner):
        assert (job, owner) == ("job", parent.id)
        return await jobs[0]["done"]

    ctx = SimpleNamespace(agents={parent.id: parent}, subagents=SimpleNamespace(startActivation=activate),
                          jobs=SimpleNamespace(start=start, wait=wait))
    (tmp_path / "spawn").touch()
    (tmp_path / "finish").touch()
    await exercise_overlays(ctx, tmp_path)
    assert disposed == started == (["alice", "bravo"] if fail else ["alice", "bravo", "charlie"])
    if fail:
        assert "fixture activation failed" in (tmp_path / "overlay-error.txt").read_text(encoding="utf-8")
        assert not jobs and not (tmp_path / "finished.json").exists()
    else:
        assert json.loads((tmp_path / "finished.json").read_text(encoding="utf-8")) == {
            "children": ["completed"] * 3, "job": "completed",
        }
