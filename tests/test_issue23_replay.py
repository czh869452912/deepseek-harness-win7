"""The benchmark must reject partial observations before computing tails."""

import json
from types import SimpleNamespace

import pytest

from scripts.issue23.fixture import history
from scripts.issue23.report import stats, summarize, validate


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
