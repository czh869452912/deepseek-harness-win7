"""Trusted wheel input for the mixed-history Win7 replay. Timings are diagnostics."""

import json
import math
import time

if __package__:
    from .mixed import LIVE_CALLS, LIVE_STEPS, REVIEW_FILES, TURNS
else:
    from mixed import LIVE_CALLS, LIVE_STEPS, REVIEW_FILES, TURNS


def check_scroll(name, sample):
    # Good frame times are meaningless if the preview took the whole gesture.
    target = "preview" if name == "inside" else "chat"
    if sample["after"]["errors"]:
        raise RuntimeError("Page error during %s" % name)
    if name == "away" and sample["wheel"]["preview"]:
        raise RuntimeError("Preview captured a conversation wheel gesture")
    if any(n for key, n in sample["wheel"].items() if key != target):
        raise RuntimeError("Wheel left %s during %s" % (target, name))
    if sample["wheel"].get(target, 0) < 1 or sample["span"][target] < 1000:
        raise RuntimeError("Insufficient %s movement at %s" % (target, name))


def exercise(mode, ev, call, wait, metric, snap, shot, result, data):
    def node(selector):
        return "document.querySelector(" + json.dumps(selector) + ")"

    chat = node("[data-conversation-scroll]")
    preview = node("[data-changes-hover-preview]")
    row = node("[data-changed-files][data-single] button, [data-changed-files] li button")
    review = node("[data-sidebar-right-open] [data-changes-review] [data-review-view]")

    def point(element, y=.5):
        return wait(lambda: ev("""(()=>{const e=%s;if(!e)return;const b=e.getBoundingClientRect(),
            x=b.left+b.width/2,y=b.top+b.height*%s;
            return e.contains(document.elementFromPoint(x,y))?{x,y}:null})()""" % (element, y)), 12)

    def mouse(kind="mouseMoved", **kwargs):
        call("Input.dispatchMouseEvent", type=kind, **kwargs)

    def press(element):
        pos = point(element)
        mouse(**pos)
        for kind in ("mousePressed", "mouseReleased"):
            mouse(kind, button="left", clickCount=1, **pos)
        time.sleep(1.2)

    def leave():
        mouse(x=15, y=105)
        wait(lambda: not ev("!!" + preview), 8)

    def hover(name):
        leave()
        ev(row + ".scrollIntoView({block:'center'})")
        time.sleep(.4)
        pos = point(row)
        ev("""(()=>{const w=window.hoverTime={worst:0,start:performance.now()};let last=w.start;
            const frame=()=>{const t=performance.now();w.worst=Math.max(w.worst,t-last);last=t;
              if(!w.done)requestAnimationFrame(frame)};requestAnimationFrame(frame)})()""")
        mouse(**pos)
        wait(lambda: ev("!!" + preview + "?.querySelector('[data-diff-line]')"), 15)
        time.sleep(.5)
        result.setdefault("hovers", {})[name] = ev("""(()=>{const p=%s;window.hoverTime.done=true;
          return {rows:p.querySelectorAll('[data-diff-line]').length, nodes:p.querySelectorAll('*').length,
            worst:window.hoverTime.worst, rect:p.getBoundingClientRect().toJSON()}})()""" % preview)
        shot("-" + name)
        return pos

    def measure(label, pos=None):
        if pos is None:
            leave()
            pos = point(chat, .4)
            mouse(**pos)
            mouse("mouseWheel", deltaX=0, deltaY=-300, **pos)
            time.sleep(.4)
            ev("(()=>{const s=%s;s.scrollTop=s.scrollHeight-s.clientHeight-1650})()" % chat)
            time.sleep(.7)
        else:
            mouse(**pos)
            time.sleep(.2)
        start = metric()
        ev("""(()=>{const chat=%s,preview=%s, wheel={chat:0,preview:0,other:0},gaps=[];
          const positions={chat:[chat.scrollTop],preview:[0]};
          function scroll(e){if(e.target===chat)positions.chat.push(chat.scrollTop);
            else if(preview?.contains(e.target))positions.preview.push(e.target.scrollTop)}
          function onWheel(e){wheel[chat.contains(e.target)?'chat':preview?.contains(e.target)?'preview':'other']++}
          window.addEventListener('wheel',onWheel,{passive:true,capture:true});
          window.addEventListener('scroll',scroll,true);
          let handle,last=performance.now();
          const frame=()=>{const now=performance.now();gaps.push(now-last);last=now;handle=requestAnimationFrame(frame)};
          handle=requestAnimationFrame(frame);
          window.finishWheel=()=>{cancelAnimationFrame(handle);window.removeEventListener('wheel',onWheel,true);
            window.removeEventListener('scroll',scroll,true);delete window.finishWheel;
            const range=a=>Math.max(...a)-Math.min(...a);
            return {wheel,gaps,span:{chat:range(positions.chat),preview:range(positions.preview)}}}})()""" % (chat, preview))
        begin = time.monotonic()
        for i in range(100):
            time.sleep(max(0, begin + i * .026 - time.monotonic()))
            dy = (-55 if i < 50 else 55) * (-1 if label == "inside" else 1)
            mouse("mouseWheel", deltaX=0, deltaY=dy, **pos)
        time.sleep(.36)
        sample = result["scrollSamples"][label] = ev("window.finishWheel()")
        end = metric()
        gaps = sorted(sample["gaps"])
        if not gaps:
            raise RuntimeError("No animation frame during %s" % label)
        sample.update(p95=gaps[math.ceil(.95 * len(gaps))-1], worst=gaps[-1],
                      metrics={key: end[key]-start[key] for key in
                               ("Timestamp", "TaskDuration", "RecalcStyleDuration", "LayoutDuration", "ScriptDuration")})
        sample["after"] = snap()
        metrics = sample["metrics"]
        busy = 100 * metrics["TaskDuration"] / metrics["Timestamp"]
        print(label, sample["wheel"], sample["span"], "p95 %.1f ms, busy %.1f%%" % (sample["p95"], busy),
              flush=True)

    def validate():
        # Keep the later diagnostics (including the closed dock) even if the
        # first gesture regresses. Any such run still exits unsuccessfully.
        for label, sample in result["scrollSamples"].items():
            check_scroll(label, sample)

    def turn_ready():
        if (data / "turn-error.txt").exists():
            raise RuntimeError((data / "turn-error.txt").read_text(encoding="utf-8"))
        return (data / "turn.json").is_file()

    result.update(scrollMode=mode, scrollSamples={})
    result["turn"] = json.loads((data / "state.json").read_text(encoding="utf-8"))
    if result["turn"] != [TURNS, TURNS]:
        raise RuntimeError("Unexpected mixed history")
    if result["page"] == "full":
        def count():
            return ev("document.querySelectorAll('[data-turn-process]').length")
        while count() < TURNS:
            loaded = count()
            ev(node("[data-chat-history] button") + ".click()")
            wait(lambda: count() > loaded, 30)
            time.sleep(.6)
    ev("(()=>{const s=%s;s.scrollTop=s.scrollHeight})()" % chat)
    time.sleep(1)
    result["history"] = snap()
    (data / "begin").touch()
    if mode == "live":
        for step in LIVE_STEPS:
            wait(lambda: (data / ("step-%d" % step)).exists() or turn_ready(), 60)
            if turn_ready():
                raise RuntimeError("Live turn ended before step %d" % step)
            measure("step%d" % step)
    wait(turn_ready, 60)
    turn = result["followup"] = json.loads((data / "turn.json").read_text(encoding="utf-8"))
    if (turn["last"]["type"] != "turn/end" or turn["last"]["data"]["reason"]["kind"] != "completed"
            or turn["errors"] or turn["calls"] != REVIEW_FILES.get(mode, LIVE_CALLS)):
        raise RuntimeError("Mixed turn failed: %r" % turn)
    if mode == "live":
        validate()
        return
    if not turn["changes"]:
        raise RuntimeError("Missing workspace changes announcement")
    wait(lambda: ev("!!" + row), 15)
    time.sleep(1.2)
    measure("before")
    measure("away", hover("from-row"))
    leave()
    measure("after-hover")
    hover("into-preview")
    measure("inside", point(preview))
    leave()
    press(row)
    wait(lambda: ev("!!" + review + "?.querySelector('[data-diff-line]')"), 15)
    time.sleep(1)
    ev("(()=>{const d=%s;d.scrollTop=4450;d.scrollLeft=51})()" % review)
    offsets = "[%s.scrollTop,%s.scrollLeft]" % (review, review)
    result["position"] = ev(offsets)
    measure("open")
    press(node("[data-sidebar-right-open] [data-sidebar-right-toggle]"))
    wait(lambda: not ev("!!" + review), 8)
    measure("closed")
    press(node("[data-sidebar-right-expand]"))
    wait(lambda: ev("!!" + review), 12)
    result["restored"] = ev(offsets)
    shot("-reopened")
    if result["position"][0] <= 0 or result["restored"] != result["position"]:
        raise RuntimeError("Review scroll position was lost")
    validate()
