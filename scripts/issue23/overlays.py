"""Controlled Web and Desktop checks for issue 27, separate from the More benchmark."""

import json
import time


def check_snapshot(state, baseline, panel_open):
    anchor, color = state["anchor"], state["color"]
    if state["screen"] != [1280, 800] or state["state"] != "visible" or state["protocol"] != baseline["protocol"]:
        raise RuntimeError("Overlay sample taken outside the controlled viewport")
    if state["errors"] or color["errors"] or anchor["error"]:
        raise RuntimeError("Page or compatibility error")
    if not color["indexedScopes"] or color["fullScans"] != baseline["color"]["fullScans"]:
        raise RuntimeError("Overlay disabled the palette index or forced a full scan")
    if anchor["active"] or anchor["targets"] or anchor["observers"] or anchor["localTarget"] != panel_open:
        raise RuntimeError("Unexpected overlay owner or stale observer")
    if anchor["documentQueries"] != baseline["anchor"]["documentQueries"]:
        raise RuntimeError("Known panels triggered document-wide anchor discovery")


def exercise(ev, call, esc, metric, snap, shot, result, data):
    trigger = {
        "subagents": "document.querySelector('[data-subagent-count]')?.closest('button')",
        "jobs": "document.querySelector('[data-job-count]')?.closest('button')",
    }
    panel = "document.querySelector('[data-dsh-menu-position]')"
    stages = result["stages"] = {}
    start = result["start"]
    result["turn"] = json.loads((data / "state.json").read_text(encoding="utf-8"))
    if result["turn"] != [141, 141] or start["protocol"] != ("http:" if result["mode"] == "web" else "dsh-app:"):
        raise RuntimeError("Wrong session or transport")
    if start["rows"] != (564 if result["page"] == "full" else 100):
        raise RuntimeError("Incomplete mounted history")
    if result["page"] == "full" and result["pages"] != [100, 200, 300, 400, 500, 564]:
        raise RuntimeError("Incomplete paging")
    check_snapshot(start, start, False)

    def wait_for(test, label, timeout=15):
        limit = time.monotonic() + timeout
        while time.monotonic() < limit:
            if (data / "overlay-error.txt").exists():
                raise RuntimeError("Fixture failed, see overlay-error.txt")
            if test():
                return
            time.sleep(0.08)
        shot("-failure")
        raise TimeoutError(label)

    def measure(stage, opened=False):
        time.sleep(0.5)
        before = metric()
        time.sleep(2)
        after = metric()
        duration = after["Timestamp"] - before["Timestamp"]
        state = snap()
        stages[stage] = dict(
            seconds=duration, state=state,
            layoutsPerSecond=(after["LayoutCount"] - before["LayoutCount"]) / duration,
            mainThreadMsPerSecond=1000 * (after["TaskDuration"] - before["TaskDuration"]) / duration,
            styleMsPerSecond=1000 * (after["RecalcStyleDuration"] - before["RecalcStyleDuration"]) / duration,
        )
        check_snapshot(state, start, opened)

    def button_center(selector):
        coords = ev("(()=>{const el=" + selector + ",b=el.getBoundingClientRect();"
                    "const x=b.x+b.width/2,y=b.y+b.height/2;"
                    "return el.contains(document.elementFromPoint(x,y)) ? {x,y} : null})()")
        if not coords:
            shot("-obstructed")
            raise RuntimeError("Button is obscured: " + selector)
        return coords

    def click(coords):
        for event in ("mouseMoved", "mousePressed", "mouseReleased"):
            call("Input.dispatchMouseEvent", type=event, button="none" if event == "mouseMoved" else "left",
                 clickCount=1, **coords)

    def open_panel(kind):
        coords = button_center(trigger[kind])
        ev("""window.openMs=null;document.addEventListener('mousedown',e=>{
            const t=e.timeStamp;
            function frame(){
              const el=document.querySelector('[data-dsh-menu-position]');
              if(el) requestAnimationFrame(()=>{window.openMs=performance.now()-t});
              else if(performance.now()-t<10000) requestAnimationFrame(frame)
            }
            requestAnimationFrame(frame)
        },{once:true,capture:true})""")
        click(coords)
        wait_for(lambda: ev("window.openMs !== null && " + panel + "?.dataset.dshMenuPosition === " +
                            json.dumps(kind)), kind)
        labels = ["Review alice", "Review bravo", "Review charlie"] if kind == "subagents" else ["Overlay fixture"]
        wait_for(lambda: ev(json.dumps(labels) + ".every(text => " + panel + "?.innerText.includes(text))"), "panel rows")
        measure(kind, True)
        geometry = ev("({panel:" + panel + ".getBoundingClientRect().toJSON(),trigger:" + trigger[kind] +
                      ".getBoundingClientRect().toJSON(),openMs:window.openMs})")
        stages[kind].update(geometry)
        box, button = geometry["panel"], geometry["trigger"]
        if (abs(box["left"] - button["left"]) > 1 or abs(box["top"] - button["bottom"] - 5) > 1
                or box["right"] > start["screen"][0] or box["bottom"] > start["screen"][1]):
            raise RuntimeError("Panel missed trigger or viewport: " + kind)
        shot("-" + kind)
        esc()
        call("Input.dispatchMouseEvent", type="mouseMoved", x=2, y=2)
        wait_for(lambda: ev("!" + panel + " && !window.__dshAnchorCompatibility.localTarget"), "dismiss " + kind)

    measure("idle")
    (data / "spawn").touch()
    active = " && ".join(el + "?.querySelector('[data-state=ongoing]')" for el in trigger.values())
    wait_for(lambda: ev("!!(" + active + ")"), "running indicators", 30)
    measure("running")
    open_panel("subagents")
    open_panel("jobs")
    before = snap()
    for i in range(6):
        call("Input.dispatchMouseEvent", type="mouseMoved", x=200 if i % 2 == 0 else 580, y=240)
        time.sleep(0.14)
    after = snap()
    result["mouseMoveDeltas"] = {
        key: after[scope][key] - before[scope][key]
        for scope, key in (("color", "computedReads"), ("color", "fullScans"), ("anchor", "documentQueries"))
    }
    measure("dismissed")
    (data / "finish").touch()
    wait_for(lambda: (data / "finished.json").exists(), "completion", 30)
    result["completion"] = json.loads((data / "finished.json").read_text(encoding="utf-8"))
    if result["completion"] != dict(children=["completed"] * 3, job="completed"):
        raise RuntimeError("Incomplete child or job run")
    wait_for(lambda: ev(" && ".join("!" + el + "?.querySelector('[data-state=ongoing]')"
                                    for el in trigger.values())), "indicator cleanup")
    measure("completed")
    # Win7 with the stock shell displays a first-run upgrade notice. Leave it
    # visible throughout the measurement and exercise its actual close button.
    notice = "document.getElementById('dsh-win7-environment-notice')"
    if ev("!!" + notice):
        result["notice"] = []
        for width in (1280, 520):
            if width == 520:
                call("Emulation.setDeviceMetricsOverride", width=width, height=600, deviceScaleFactor=1, mobile=False)
                wait_for(lambda: ev("innerWidth === 520"), "narrow desktop")
            box = ev(notice + ".getBoundingClientRect().toJSON()")
            result["notice"].append(box)
            if not (0 <= box["top"] < box["bottom"] <= 40 and 84 <= box["left"] < box["right"] <= width - 150):
                raise RuntimeError("Environment notice overlaps window controls or conversation")
            button_center(notice + ".querySelector('button:first-of-type')")
            close = button_center(notice + ".querySelector('button:last-of-type')")
        shot("-narrow")
        click(close)
        wait_for(lambda: ev("!" + notice + " && localStorage.getItem('dsh-win7-environment-dismissed')==='1'"),
                 "dismiss environment notice")
