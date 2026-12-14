"""Validate guest observations before pooling identical issue 23 experiments."""

import argparse
import json
import math
import re
from collections import defaultdict
from pathlib import Path
from statistics import median


def require(valid, reason):
    if not valid:
        raise ValueError(reason)


def validate(run):
    require("error" not in run, run.get("error"))
    require(run["turn"] == [141, 141], "unseeded agent or session")
    require(re.fullmatch("[a-f0-9]{64}", run["adapter"]), "invalid adapter hash")
    require(run["mode"] in ("web", "desktop"), "unknown entry")
    desktop = run["mode"] == "desktop"
    require(
        run["version"]["product"] == ("Chrome/108.0.5359.215" if desktop else "Chrome/108.0.5359.0"),
        "unexpected Chromium version",
    )
    if desktop:
        require("Electron/22.3.27" in run["version"]["userAgent"], "unexpected Electron version")
    before, after = run["before"], run["after"]
    for state in (before, after):
        require(
            state["state"] == "visible" and state["screen"] == [1280, 800], "viewport or visibility changed"
        )
        require(state["protocol"] == ("dsh-app:" if desktop else "http:"), "wrong transport")
        require(
            not state["errors"] and not state["color"]["errors"] and not state["anchor"]["error"],
            "page errors",
        )
    require(before["rows"] == {"default": 100, "full": 564}[run["page"]], "wrong history size")
    if run["page"] == "full":
        require(run["pages"] == [100, 200, 300, 400, 500, 564], "incomplete paging")
    require(0 <= run["firstBlock"] < 10, "no early increment")
    sent = run["sent"]
    require(
        len(sent) == 760 and all(row[:2] == [142, i] for i, row in enumerate(sent)),
        "wrong turn or send order",
    )
    require(
        all(math.isfinite(row[2]) and row[2] >= 0 for row in sent)
        and all(a[2] < b[2] for a, b in zip(sent, sent[1:])),
        "bad send clock",
    )
    require(run["blocks"] == ["STREAM-%03d" % i for i in range(760)], "incomplete rendered history")
    top, height, client = after["scroll"]
    require(abs(top + client - height) <= 1 and run["scrolled"]["scroll"][0] < top, "scroll or follow failed")
    require(len(run["samples"]) == 72, "incomplete samples")
    previous = run["firstBlock"]
    for i, pair in enumerate(run["samples"]):
        require(
            pair["index"] == i and max(previous, 10 + i * 10) <= pair["block"] <= pair["end"] < 759,
            "invalid sample order or stream already complete",
        )
        previous = pair["end"]
        for kind in ("input", "menu"):
            item = pair[kind]
            require(0 <= item["first"] <= item["raf"] and math.isfinite(item["raf"]), "invalid frames")
            require(
                math.isfinite(item["queue"]) and math.isfinite(item["RecalcStyleDuration"]), "invalid metrics"
            )
        rect = pair["menu"]["rect"]
        require(
            0 <= rect["left"] < rect["right"] <= 1280 and 0 <= rect["top"] < rect["bottom"] <= 800,
            "menu out of view",
        )
    return (
        run["mode"],
        run["page"],
        run["adapter"],
        run["platform"],
        run["python"],
        run["version"]["product"],
        run["isolated_vm"],
    )


def stats(values):
    ordered = sorted(values)
    n = len(ordered)

    def nearest(p):
        return round(ordered[math.ceil(n * p / 100) - 1], 2)

    return {
        "n": n,
        "median": round(median(ordered), 2),
        "p95": nearest(95),
        "p99": nearest(99) if n >= 100 else None,
        "max": nearest(100),
    }


def measure(runs, start=0, stop=72):
    pairs = [(run["run"], pair) for run in runs for pair in run["samples"][start:stop]]
    result = {}
    for kind in ("input", "menu"):
        items = [pair[kind] for _, pair in pairs]
        metrics = {
            key: stats([event[key] for event in items]) for key in ("raf", "queue", "RecalcStyleDuration")
        }
        name, pair = max(pairs, key=lambda x, k=kind: x[1][k]["raf"])
        metrics["worst"] = {"run": name, "sample": pair["index"], "block": pair["block"]}
        result[kind] = metrics
    return result


def summarize(observations):
    groups = defaultdict(list)
    names = set()
    for run in observations:
        key = validate(run)
        require(run["run"] not in names, "duplicate run")
        names.add(run["run"])
        groups[key].append(run)
    result = []
    for key, runs in groups.items():
        mode, page, adapter, platform, python, engine, isolated = key
        result.append(
            {
                "mode": mode,
                "page": page,
                "adapter": adapter,
                "platform": platform,
                "python": python,
                "engine": engine,
                "isolated_vm": isolated,
                "runs": {run["run"]: measure([run]) for run in runs},
                "pooled": measure(runs),
                "segments": [measure(runs, i, i + 24) for i in (0, 24, 48)],
                "menuFallbacks": sum(not p["menu"]["local"] for run in runs for p in run["samples"]),
                "deltas": {
                    metric: sum(run["after"][name][metric] - run["before"][name][metric] for run in runs)
                    for name, metric in (
                        ("anchor", "documentQueries"),
                        ("color", "fullScans"),
                        ("color", "scopeQueries"),
                        ("color", "styleScans"),
                    )
                },
            }
        )
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", nargs="+", type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    groups = summarize(json.loads(f.read_text(encoding="utf-8")) for f in args.inputs)
    with args.out.open("x", encoding="utf-8") as stream:
        json.dump(groups, stream, indent=2, allow_nan=False)
