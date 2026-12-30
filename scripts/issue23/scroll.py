"""Trusted wheel input for the mixed-history Win7 replay. Timings are diagnostics."""

import json
import math
import time

if __package__:
    from .mixed import FOLLOWUP_MODES, LIVE_CALLS, LIVE_STEPS, REVIEW_FILES, TURNS, first_turn
else:
    from mixed import FOLLOWUP_MODES, LIVE_CALLS, LIVE_STEPS, REVIEW_FILES, TURNS, first_turn


def check_scroll(name, sample):
    # Good frame times are meaningless if the preview took the whole gesture.
    target = "preview" if name == "inside" else "chat"
    if sample["after"]["errors"]:
        raise RuntimeError("Page error during %s" % name)
    if name == "dwell" and sample["mounted"]:
        raise RuntimeError("Preview mounted during a scroll begun before hover opened")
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
          let mounted=!!preview;
          const observer=%s && new MutationObserver(changes=>{
            for(const change of changes)for(const n of change.addedNodes)
              if(n.querySelector?.('[data-changes-hover-preview]'))mounted=true;
          });
          if(observer)observer.observe(document.body,{childList:true});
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
            if(observer)observer.disconnect();
            window.removeEventListener('scroll',scroll,true);delete window.finishWheel;
            const range=a=>Math.max(...a)-Math.min(...a);
            return {wheel,gaps,mounted,span:{chat:range(positions.chat),preview:range(positions.preview)}}}})()""" %
           (chat, preview, json.dumps(label == "dwell")))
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
        print(label, sample["wheel"], sample["span"], "%.2f s, p95 %.1f ms, worst %.1f ms, busy %.1f%%" %
              (metrics["Timestamp"], sample["p95"], sample["worst"], busy), flush=True)

    def validate():
        # Keep the later diagnostics (including the closed dock) even if the
        # first gesture regresses. Any such run still exits unsuccessfully.
        for label, sample in result["scrollSamples"].items():
            check_scroll(label, sample)

    def turn_ready(receipt):
        if (data / "turn-error.txt").exists():
            raise RuntimeError((data / "turn-error.txt").read_text(encoding="utf-8"))
        return (data / receipt).is_file()

    def finish_turn(receipt, expected):
        wait(lambda: turn_ready(receipt), 60)
        turn = json.loads((data / receipt).read_text(encoding="utf-8"))
        if (turn["last"]["type"] != "turn/end" or turn["last"]["data"]["reason"]["kind"] != "completed"
                or turn["errors"] or turn["calls"] != expected):
            raise RuntimeError("Mixed turn failed: %r" % turn)
        return turn

    offsets = "[%s.scrollTop,%s.scrollLeft]" % (review, review)

    def open_review():
        ev(row + ".scrollIntoView({block:'center'})")
        time.sleep(.4)
        press(row)
        wait(lambda: ev("!!" + review + "?.querySelector('[data-diff-line]')"), 15)
        time.sleep(1)
        ev("(()=>{const d=%s;d.scrollTop=4450;d.scrollLeft=51})()" % review)
        result["position"] = ev(offsets)

    def close_dock():
        press(node("[data-sidebar-right-open] [data-sidebar-right-toggle]"))
        wait(lambda: not ev("!!document.querySelector('[data-sidebar-right-open]')"), 8)

    expand = node("[data-sidebar-right-expand]")

    def workspace():
        def new_tab(kind):
            guide = "[data-sidebar-right-guide-entry=%s]" % kind
            if not ev("!!" + node("[data-sidebar-right-open] " + guide) + "?.getClientRects().length"):
                press(node("[data-sidebar-right-open] button[data-dockkit-add-tab]"))
            press(node(guide + (" button" if kind == "terminal" else "")))

        press(expand)
        new_tab("files")
        file_button = node('[data-files-entry=file][data-files-path$="audit_1.py"] button')
        wait(lambda: ev("!!" + file_button), 12)
        measure("files")
        close_dock()
        measure("closedFiles")
        measure("closedFilesAgain")

        press(expand)
        press(file_button)
        code = node("[data-sidebar-right-open] [data-code-preview] [data-code-block-content]")
        wrap = node("[data-sidebar-right-open] [data-textpreview-tool=wrap]")
        wait(lambda: ev("!!" + code + " && !!" + wrap), 12)
        if ev(wrap + ".getAttribute('aria-pressed') === 'true'"):
            press(wrap)
        wait(lambda: ev("(()=>{const e=%s;return e.scrollWidth>e.clientWidth && e.scrollHeight>6000})()" % code), 12)
        code_offsets = "[%s.scrollTop,%s.scrollLeft]" % (code, code)
        ev("(()=>{const e=%s;e.scrollTop=4450;e.scrollLeft=51})()" % code)
        time.sleep(.5)
        result["codePosition"] = ev(code_offsets)
        measure("code")
        close_dock()
        measure("closedCode")
        press(expand)
        wait(lambda: ev("!!" + code), 12)
        result["codeRestored"] = ev(code_offsets)
        if min(result["codePosition"]) <= 0 or result["codePosition"] != result["codeRestored"]:
            raise RuntimeError("Code preview did not preserve both scroll axes")

        new_tab("terminal")
        wait(lambda: ev("!!document.querySelector('[data-sidebar-terminal] .xterm-screen')"), 12)
        measure("terminal")
        close_dock()
        measure("closedTerminal")

    def live_turn(receipt):
        # With a previous edit, scroll before opening, while open and after closing
        # the same review, without ever pausing the real read calls.
        for step in LIVE_STEPS:
            wait(lambda: (data / ("step-%d" % step)).exists() or turn_ready(receipt), 60)
            if turn_ready(receipt):
                raise RuntimeError("Live turn ended before step %d" % step)
            label = "step%d" % step
            measure(label)
            if turn_ready(receipt):
                raise RuntimeError("Live turn ended during " + label)
            if mode in FOLLOWUP_MODES:
                opened = result["scrollSamples"][label]["reviewOpen"] = ev("!!" + review)
                if opened != (mode == "combined" and step == LIVE_STEPS[1]):
                    raise RuntimeError("Unexpected review state at " + label)
                if mode == "control":
                    continue
                if step == LIVE_STEPS[0]:
                    open_review()
                elif step == LIVE_STEPS[1]:
                    close_dock()
        return finish_turn(receipt, LIVE_CALLS)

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
        result["followup"] = live_turn("turn.json")
        validate()
        return
    turn = result["followup"] = finish_turn("turn.json", REVIEW_FILES[first_turn(mode)])
    if not turn["changes"]:
        raise RuntimeError("Missing workspace changes announcement")
    wait(lambda: ev("!!" + row), 15)
    time.sleep(1.2)
    if mode in FOLLOWUP_MODES:
        (data / "begin-live").touch()
        result["liveFollowup"] = live_turn("live-turn.json")
        measure("settled")
        measure("settledAgain")
        if mode == "control":
            validate()
            return
    else:
        measure("before")
        # Start the gesture inside the file row's 500 ms dwell, and check
        # even a short-lived portal that closes before the last sample.
        leave()
        ev(row + ".scrollIntoView({block:'center'})")
        time.sleep(.4)
        measure("dwell", point(row))
        if mode == "workspace":
            workspace()
        else:
            measure("away", hover("from-row"))
            leave()
            measure("after-hover")
            hover("into-preview")
            measure("inside", point(preview))
            leave()
        open_review()
        measure("open")
        close_dock()
        measure("closed")
    press(expand)
    wait(lambda: ev("!!" + review), 12)
    result["restored"] = ev(offsets)
    shot("-reopened")
    if result["position"][0] <= 0 or result["restored"] != result["position"]:
        raise RuntimeError("Review scroll position was lost")
    validate()
