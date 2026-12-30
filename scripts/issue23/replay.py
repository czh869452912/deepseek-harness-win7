"""Run controlled stream, interaction, overlay or scroll replays in a checkout or isolated x64 runtime."""

import argparse
import base64
import hashlib
import json
import os
import platform
import shutil
import socket
import subprocess
import sys
import time
import traceback
import urllib.parse
from pathlib import Path
from urllib.request import urlopen

base = Path(__file__).resolve().parent
if not __package__:
    # Inside a guest the driver can sit next to python.exe. In a checkout,
    # running this file directly only puts scripts/issue23 on sys.path.
    sys.path.insert(0, str(base))
    if base.name == "issue23" and base.parent.name == "scripts":
        sys.path.insert(0, str(base.parent.parent))
from dsh.host.browser_compat.plugin import SCRIPT
from wsproto import ConnectionType, WSConnection
from wsproto import events


class Debugger:
    def __init__(self, address):
        parsed = urllib.parse.urlsplit(address)
        if parsed.scheme != "ws" or parsed.hostname != "127.0.0.1":
            raise ValueError("Non-local debugger")
        self.socket = socket.create_connection((parsed.hostname, parsed.port), timeout=60)
        self.protocol = WSConnection(ConnectionType.CLIENT)
        self.serial = 0
        self.messages = iter(self.receive())
        self.socket.sendall(self.protocol.send(events.Request(host=parsed.netloc, target=parsed.path)))
        if not isinstance(next(self.messages), events.AcceptConnection):
            raise ConnectionError("CDP handshake failed")

    def receive(self):
        while True:
            block = self.socket.recv(65536)
            if not block:
                raise EOFError("Chromium debugger closed")
            self.protocol.receive_data(block)
            yield from self.protocol.events()

    def call(self, method, **params):
        self.serial += 1
        rpc = {"id": self.serial, "method": method, "params": params}
        self.socket.sendall(self.protocol.send(events.TextMessage(data=json.dumps(rpc))))
        text = []
        for event in self.messages:
            if not isinstance(event, events.TextMessage):
                continue
            text.append(event.data)
            if not event.message_finished:
                continue
            message = json.loads("".join(text))
            text.clear()

            if message.get("id") == self.serial:
                if "error" in message:
                    raise RuntimeError(message["error"])
                return message["result"]


def wait(test, timeout=60):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        answer = test()
        if answer:
            return answer
        time.sleep(0.1)
    raise TimeoutError(getattr(test, "__name__", "operation"))


def configure_viewport(args, ev, call):
    # A CDP target exists before Electron has published its native caption.
    # Resizing at that point can leave Blink 108 emulating a window without a
    # title bar. Require the real overlay before testing visible desktop UI.
    if args.mode == "desktop" and not args.offscreen and (args.overlays or args.scroll):
        def desktop_caption_ready():
            return ev(
                "document.readyState === 'complete' && !!navigator.windowControlsOverlay?.visible"
                " && document.documentElement.hasAttribute('data-windows-titlebar')"
            )

        wait(desktop_caption_ready, 30)
    call("Emulation.setDeviceMetricsOverride", width=1280, height=800, deviceScaleFactor=1, mobile=False)


def interactions(ev, call, click, press, esc, shot, result, data):
    checks = result["checks"] = []

    def verify(name, expression):
        try:
            wait(lambda: ev(expression), 8)
        except TimeoutError:
            shot("-failure")
            raise RuntimeError("Failed interaction: " + name)
        checks.append(name)

    ev("""document.querySelector('[data-turn-process="140"]').click()""")
    verify("process", "document.querySelector('[data-process-activity=read]')?.getClientRects().length")
    ev("document.querySelector('[data-process-activity=read]').click()")
    row = "document.querySelector('[data-tool=read][data-state=ok] [data-disclosure-row]')"
    verify("read", row + "?.innerText.includes('audit.txt')")
    ev(row + ".focus()")
    press("Enter", "Enter", 13)
    verify("details", "document.body.innerText.includes('issue23 sample details')")
    shot("-tool")
    press("Enter", "Enter", 13)
    verify("collapse", row + ".getAttribute('aria-expanded')==='false'")
    steering = "document.querySelector('[data-chat-flow-kind=steering][data-dsh-host-slot-start]" \
               "[data-dsh-host-slot-batch][data-dsh-host-earlier-message]')"
    verify("steering", steering + "?.innerText.includes('Check details')")
    call("Input.dispatchMouseEvent", type="mouseMoved", x=2, y=2)
    opacity = "getComputedStyle(" + steering + ".querySelector('[data-clock]')).opacity"
    verify("hidden", opacity + "==='0'")
    ev(steering + """.querySelector('button[aria-label="Copy"]').focus()""")
    verify("focus", opacity + "==='1'")
    ev("document.querySelector('[data-composer-input]').focus()")
    verify("blur", opacity + "==='0'")
    click("Account menu")
    verify("account", """[...document.querySelectorAll('[role=menuitem]')].some(e=>{
        if(!e.textContent.includes('Settings')||!e.getClientRects().length)return false;
        const b=e.getBoundingClientRect();
        return e.contains(document.elementFromPoint(b.x+b.width/2,b.y+b.height/2)) &&
            !e.getAnimations({subtree:true}).some(a=>a.playState==='running')})""")
    time.sleep(0.35)
    click("Settings")
    modal = "document.querySelector('[data-shortcut-modal=settings] nav')"
    verify("settings", "!!" + modal)
    shot("-settings")
    esc()
    verify("close", "!" + modal)
    for scheme in ("dark", "light"):
        call("Emulation.setEmulatedMedia", features=[dict(name="prefers-color-scheme", value=scheme)])
        verify(scheme, "getComputedStyle(document.documentElement).colorScheme===" + json.dumps(scheme))
        shot("-" + scheme)
    click("Plugins")
    discover = "document.body.innerText.split('\\n').includes('Discover')"
    verify("discover", discover)
    for action in ("disable", "enable"):
        (data / action).touch()
        verify(action, ("!" if action == "disable" else "") + discover)
    click("Discover")
    verify("remounted", "document.body.innerText.includes('Add index source')")
    shot("-plugins")
    click("Audit session")
    verify("return", "document.body.innerText.includes('Audit assistant reply')")


def run(args):
    mode = args.mode
    data = args.out.resolve()
    data.mkdir(parents=True)
    if args.interactions:
        (data / "interactions").touch()
    if args.overlays:
        (data / "overlays").touch()
    if args.scroll:
        (data / "scroll-mode").write_text(args.scroll, encoding="utf-8")
    result = {
        "mode": mode,
        "page": args.page,
        "run": data.name,
        "platform": platform.platform(),
        "python": platform.python_version(),
        "adapter": hashlib.sha256(SCRIPT.encode()).hexdigest(),
        "isolated_vm": args.isolated_vm,
        "offscreen": args.offscreen,
    }
    commands = subprocess.CREATE_NO_WINDOW
    host = browser = session = None
    try:
        root = Path.cwd()
        if mode == "web":
            host = subprocess.Popen(
                [sys.executable, str(base / "fixture.py"), str(data)],
                cwd=str(Path.cwd()),
                stdin=subprocess.DEVNULL,
                creationflags=commands,
                stdout=(data / "host.log").open("w", encoding="utf-8"),
                stderr=subprocess.STDOUT,
            )
            wait(lambda: (data / "ready.json").is_file() or host.poll() is not None)
            if host.poll() is not None:
                raise RuntimeError("Host exited with " + str(host.returncode))
            url = json.loads((data / "ready.json").read_text(encoding="utf-8"))["url"]
            argv = [
                str(args.browser.resolve() if args.browser else root / "dsh/office/bin/x64/browser/chrome.exe"),
                "--no-sandbox",
                "--remote-debugging-port=" + str(args.port),
                "--user-data-dir=" + str(data / "browser-profile"),
                "--lang=en-US",
                "--window-size=1440,900",
                "--disable-background-networking",
                "about:blank",
            ]
            if args.offscreen:
                argv.insert(1, "--headless")
        else:
            root = Path.cwd()
            # Redirect only the disposable development copy to a test Host bootstrap.
            app = data / "desktop"
            shutil.copytree(root / "apps/desktop", app)
            carrier = app / "host-process.cjs"
            code = carrier.read_text(encoding="utf-8")
            entry = "'-m','dsh.host.desktop.process'"
            if code.count(entry) != 1:
                raise RuntimeError("Desktop launch contract changed")
            carrier.write_text(code.replace(entry, json.dumps(str(base / "fixture.py"))), encoding="utf-8")
            if args.offscreen:
                main = app / "main.cjs"
                code = main.read_text(encoding="utf-8")
                show = "if(!window.isDestroyed())window.show();"
                prefs = "webPreferences:{"
                if code.count(show) != 1 or prefs not in code:
                    raise RuntimeError("Desktop window contract changed")
                main.write_text(code.replace(show, "").replace(
                    prefs, prefs + "offscreen:true,backgroundThrottling:false,", 1
                ), encoding="utf-8")
            os.environ.update(DSH_ISSUE23_WORK=str(data), DSH_TELEMETRY_MODE="DISABLED")
            argv = [
                str(args.electron.resolve()),
                str(app),
                "--root",
                str(root),
                "--python",
                sys.executable,
                "--home",
                str(data / "home"),
                "--remote-debugging-port=" + str(args.port),
                "--lang=en-US",
                "--no-sandbox",
            ]
        if not args.isolated_vm:
            argv.remove("--no-sandbox")
        browser = subprocess.Popen(
            argv,
            cwd=str(Path.cwd()),
            stdout=(data / "browser.log").open("w", encoding="utf-8"),
            stderr=subprocess.STDOUT,
            creationflags=commands,
        )

        def tabs():
            try:
                with urlopen("http://127.0.0.1:" + str(args.port) + "/json/list", timeout=1) as response:
                    return [
                        t
                        for t in json.load(response)
                        if t.get("type") == "page"
                        and (mode == "web" or t.get("url", "").startswith("dsh-app://app/"))
                    ]
            except OSError:
                return None

        session = Debugger(wait(tabs)[0]["webSocketDebuggerUrl"])
        call = session.call

        def ev(source, asynchronous=False):
            reply = call("Runtime.evaluate", expression=source, awaitPromise=asynchronous, returnByValue=True)
            if "exceptionDetails" in reply:
                raise RuntimeError(str(reply["exceptionDetails"]))
            return reply["result"].get("value")

        def point(label):
            return ev(
                """(()=>{{const key={};const el=[...document.querySelectorAll('button,[role=button],span,a,[role=menuitem]')].find(el=>
            (el.getAttribute('aria-label')===key||el.textContent.trim()===key)&&el.getClientRects().length);
            if(!el)return null;el.scrollIntoView({{block:'nearest'}});const b=el.getBoundingClientRect();return {{x:b.x+b.width/2,y:b.y+b.height/2}};}})()""".format(
                    json.dumps(label)
                )
            )

        def click(label, button="left"):
            coords = wait(lambda: point(label), 12)
            for kind in ("mouseMoved", "mousePressed", "mouseReleased"):
                call(
                    "Input.dispatchMouseEvent",
                    type=kind,
                    **coords,
                    button=button if kind != "mouseMoved" else "none",
                    clickCount=1,
                )

        def dialog(name):
            return ev(
                "!![...document.querySelectorAll('[role=dialog]')].some(e=>e.getAttribute('aria-label')==={})".format(
                    json.dumps(name)
                )
            )

        def esc():
            for kind in ("keyDown", "keyUp"):
                call(
                    "Input.dispatchKeyEvent", type=kind, key="Escape", code="Escape", windowsVirtualKeyCode=27
                )

        def metric():
            return {it["name"]: it["value"] for it in call("Performance.getMetrics")["metrics"]}

        def open_audit():
            if dialog("Preview Notice") or dialog("Internal Testing Notice"):
                ev(
                    "[...document.querySelectorAll('[role=dialog]')].find(el=>el.getAttribute('aria-label')?.includes('Notice'))?.querySelector('button')?.click()"
                )
            return dialog("Get started") or dialog("Add an API key to get started")

        call("Performance.enable")

        if mode == "web":
            call("Page.navigate", url=url)
        configure_viewport(args, ev, call)
        result["environment"] = ev(
            "({url:location.protocol,screen:[innerWidth,innerHeight],desktop:!!globalThis.__DSH_TRANSPORT__})"
        )
        try:
            wait(
                lambda: (
                    open_audit()
                    or ev(
                        "document.querySelector('#root')?.inert===false && !!document.querySelector('[data-composer-input]')"
                    )
                )
            )
        except TimeoutError:
            result["ui"] = ev(
                "({title:document.title,body:document.body.innerText.slice(0,1600),loc:location.pathname})"
            )
            raise
        if dialog("Get started"):
            click("Add API Key")
        if dialog("Add an API key to get started"):
            click("Configure later")
        try:
            click("Continue")
        except TimeoutError:
            pass
        wait(lambda: ev("document.querySelector('#root')?.inert===false"))
        click("Audit session")
        try:
            wait(lambda: ev("document.body.innerText.includes('Audit assistant reply')"), 60 if args.scroll else 15)
        except TimeoutError:
            result["page_body"] = ev("document.body.innerText.slice(0,1400)")
            raise
        result["user_agent"] = ev("navigator.userAgent")
        result["dom"] = ev(
            "({rows:document.querySelectorAll('[data-chat-flow-key]').length,elements:document.querySelectorAll('*').length})"
        )

        def press(key, code, vk):
            for kind in ("keyDown", "keyUp"):
                call("Input.dispatchKeyEvent", type=kind, key=key, code=code, windowsVirtualKeyCode=vk)

        def submit(prompt):
            ev("document.querySelector('[data-composer-input]').focus()")
            call("Input.insertText", text=prompt)
            result["draft"] = ev("document.querySelector('[data-composer-input]').textContent")
            click("Send message")

        ev(
            "window.benchErrors=0;addEventListener('error',()=>window.benchErrors++);addEventListener('unhandledrejection',()=>window.benchErrors++)"
        )
        if args.page == "full" and not args.scroll:
            result["pages"] = []
            for _ in range(7):
                n = ev("document.querySelectorAll('[data-chat-flow-key]').length")
                result["pages"].append(n)
                if n == 564:
                    break
                ev("document.querySelector('[data-chat-history] button').click()")
                wait(lambda: ev("document.querySelectorAll('[data-chat-flow-key]').length") > n, 12)
                time.sleep(0.6)
            ev(
                "(()=>{const el=document.querySelector('[data-conversation-scroll]');el.scrollTop=el.scrollHeight})()"
            )

        wait(
            lambda: ev(
                "Array.from(document.querySelectorAll('button')).some(e=>e.textContent.includes('Paced Replay'))"
            ),
            15,
        )
        result["version"] = call("Browser.getVersion")

        def snap():
            return ev("""(()=>{const s=document.querySelector('[data-conversation-scroll]');
            return {markers:document.querySelectorAll('[data-dsh-host-slot-empty]').length,errors:window.benchErrors,title:document.title,sized:document.querySelectorAll("[data-dsh-host-history-sized]").length,screen:[innerWidth,innerHeight],state:document.visibilityState,protocol:location.protocol,
            rows:s.querySelectorAll('[data-chat-flow-key]').length,elements:document.querySelectorAll('*').length,
            scroll:[s.scrollTop,s.scrollHeight,s.clientHeight],paint:performance.getEntriesByType('paint').map(e=>[e.name,e.startTime]),
            anchor:window.__dshAnchorCompatibility,color:window[Symbol.for('deepseek-win7.host.color-mix')].current.facts}})()""")

        def shot(name):
            (data / (data.name + name + ".png")).write_bytes(
                base64.b64decode(call("Page.captureScreenshot")["data"])
            )

        def phase():
            return ev(
                r"""Number(document.querySelector('[data-conversation-scroll]').textContent.match(/STREAM-(\d{3})/g)?.at(-1).slice(-3) ?? -1)"""
            )

        ev(
            """window.obs=[];new PerformanceObserver(l=>l.getEntries().forEach(e=>obs.push([e.startTime,e.duration]))).observe({type:'longtask',buffered:true})"""
        )

        def pair(i):
            row = {"index": i, "block": phase()}
            for kind in ("input", "menu"):
                key = kind == "input"
                if key:
                    ev("document.querySelector('[data-composer-input]').focus()")
                else:
                    coords = point("More")
                    call("Input.dispatchMouseEvent", type="mouseMoved", **coords)
                ev(
                    """(()=>{{window.bench=null;const key={};
                  document.addEventListener(key?'keydown':'mousedown',e=>{{
                    const t=e.timeStamp,start=performance.now();let first=null;
                    performance.mark('i23-{}-'+(key?'input':'menu'))
                    function frame(){{
                      const el=key?document.querySelector('[data-composer-input]'):
                          [...document.querySelectorAll('[role=menuitem]')].find(x=>x.textContent.includes('Browse other plugins')&&x.getClientRects().length);
                      if(el&&(!key||el.textContent.includes('q'))){{
                        if(first!=null){{
                          const a=window.__dshAnchorCompatibility;
                          window.bench={{t,queue:start-t,first,raf:performance.now()-t,local:a.localTarget,targets:a.targets,
                           rect:key?null:el.getBoundingClientRect().toJSON()}};return;
                        }} first=performance.now()-t;
                      }}else first=null;
                      if(performance.now()-t<6000) requestAnimationFrame(frame)
                    }}requestAnimationFrame(frame)
                  }},{{capture:true,once:true}})}})()""".format(json.dumps(key), i)
                )
                m = metric()
                if key:
                    call(
                        "Input.dispatchKeyEvent",
                        type="keyDown",
                        key="q",
                        code="KeyQ",
                        windowsVirtualKeyCode=81,
                        text="q",
                        unmodifiedText="q",
                    )
                    call(
                        "Input.dispatchKeyEvent", type="keyUp", key="q", code="KeyQ", windowsVirtualKeyCode=81
                    )
                else:
                    for k in ("mousePressed", "mouseReleased"):
                        call("Input.dispatchMouseEvent", type=k, **coords, button="left", clickCount=1)
                deadline = time.monotonic() + 8
                while True:
                    b = ev("window.bench")
                    if b:
                        break
                    if time.monotonic() > deadline:
                        raise RuntimeError((i, kind))
                    time.sleep(0.006)
                end = metric()
                b.update(
                    {
                        k: 1000 * (end[k] - m[k])
                        for k in ("ScriptDuration", "LayoutDuration", "RecalcStyleDuration", "TaskDuration")
                    }
                )
                row[kind] = b
                if key:
                    press("Backspace", "Backspace", 8)
                else:
                    if i == -1:
                        shot("-menu")
                    esc()
                    wait(
                        lambda: (
                            not ev(
                                """[...document.querySelectorAll('[role=menuitem]')].some(x=>x.textContent.includes('Browse other plugins')&&x.getClientRects().length)"""
                            )
                        ),
                        5,
                    )
            row["end"] = phase()
            return row

        time.sleep(0.6)
        result["start"] = snap()
        if args.scroll:
            if __package__:
                from .scroll import exercise
            else:
                from scroll import exercise
            exercise(args.scroll, ev, call, wait, metric, snap, shot, result, data)
            return
        if args.overlays:
            if __package__:
                from .overlays import exercise
            else:
                from overlays import exercise
            exercise(ev, call, esc, metric, snap, shot, result, data)
            return
        if args.interactions:
            interactions(ev, call, click, press, esc, shot, result, data)
            end = result["end"] = snap()
            if end["errors"] or end["color"]["errors"] or end["anchor"].get("error"):
                raise RuntimeError("Interaction errors")
            return
        pair(-2)
        pair(-1)
        time.sleep(0.3)
        result["warm"] = snap()
        result["still"] = [pair(i) for i in range(12)]
        time.sleep(0.3)
        result["before"] = snap()
        result["turn"] = json.loads((data / "state.json").read_text(encoding="utf-8"))
        print("still done", result["turn"])
        submit("paced-fixture")
        wait(lambda: phase() >= 0, 35)
        result["firstBlock"] = phase()
        if result["firstBlock"] >= 10:
            raise ValueError("Missed stream start")
        result["samples"] = []
        for i in range(72):
            wait(lambda: phase() >= 10 + i * 10, 35)
            row = pair(i)
            result["samples"].append(row)
            if i % 12 == 0:
                print(i, row["block"], row["end"])
        wait(lambda: phase() == 759, 40)
        wait(lambda: not point("Stop generating"), 20)
        time.sleep(1)
        result["after"] = snap()
        result["blocks"] = ev(
            r"""document.querySelector('[data-conversation-scroll]').textContent.match(/STREAM-(\d{3})/g)"""
        )
        shot("-end")
        result["scroll"] = ev(
            """new Promise(resolve=>{
          const el=document.querySelector('[data-conversation-scroll]');const gaps=[];let last,start;
          function frame(t){if(!start)start=t;if(last)gaps.push(t-last);last=t;el.scrollTop-=12;
          if(t-start>=2000)resolve(gaps);else requestAnimationFrame(frame)}requestAnimationFrame(frame)})""",
            True,
        )
        result["scrolled"] = snap()

        result["sent"] = [
            json.loads(line) for line in (data / "sent.jsonl").read_text(encoding="utf-8").splitlines()
        ]
        result["longTasks"] = ev("obs")
    except Exception:
        result["error"] = traceback.format_exc()
        raise
    finally:
        (data / "result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
        (data / "stop").touch()
        if session:
            session.socket.close()
        if browser and browser.poll() is None:
            subprocess.run(
                ["taskkill", "/PID", str(browser.pid), "/T", "/F"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            browser.wait(timeout=15)
        if host:
            try:
                host.wait(timeout=30)
            except subprocess.TimeoutExpired:
                host.terminate()
                host.wait(timeout=15)


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["web", "desktop"])
    parser.add_argument("out", type=Path, help="Fresh guest work directory")
    parser.add_argument("--port", type=int, default=18300)
    parser.add_argument("--page", choices=["default", "full"], default="default")
    parser.add_argument("--electron", type=Path)
    parser.add_argument("--browser", type=Path, help="Use an explicit Chromium 108 binary for Web")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--interactions", action="store_true", help="Check controls instead of timing a stream")
    modes.add_argument("--overlays", action="store_true", help="Exercise subagent and job panels instead of timing a stream")
    modes.add_argument("--scroll", choices=["review", "large", "live", "combined", "control", "workspace"],
                       help="Replay file previews, live tools, both (combined), the same turns without opening "
                            "the dock (control), or Files, Code, Terminal and Review (workspace)")
    parser.add_argument("--offscreen", action="store_true", help="Run an overlay or scroll probe headlessly on a development host")
    parser.add_argument(
        "--isolated-vm",
        action="store_true",
        help="Allow unsandboxed Chromium only in a disposable offline guest",
    )
    args = parser.parse_args(argv)
    if args.offscreen and not (args.overlays or args.scroll):
        parser.error("Offscreen samples must stay out of the interactive stream benchmark")
    if args.mode != "web" and args.browser:
        parser.error("Only Web accepts --browser")
    if args.interactions and args.page != "default":
        parser.error("Interaction checks use their own default-page fixture")
    if args.mode == "desktop" and not args.electron:
        parser.error("Desktop requires --electron")
    return args


if __name__ == "__main__":
    run(parse_args())
