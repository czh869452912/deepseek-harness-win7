"""Offline multi-step conversation for the optional --scroll replay."""

import asyncio
import json
import traceback

from dsh.core.session.current_session import CurrentSession
from dsh.llm.message import create_user_message


TURNS = 5
STEPS = 64
REVIEW_FILES = {"review": 6, "large": 1}
LIVE_CALLS = 90
LIVE_STEPS = (16, 45, 80)
FOLLOWUP_MODES = ("combined", "control")


def first_turn(mode):
    # These replays differ only in how the driver uses the same edited file.
    return "large" if mode in FOLLOWUP_MODES or mode == "workspace" else mode


def historical_call(index):
    # History only. The live adapter below executes just read/write in the new workspace.
    return (
        ("grep", dict(pattern="validate_row", path="src", output_mode="content")),
        ("glob", dict(pattern="**/*.py", path="src")),
        ("read", dict(file_path="src/tables.py", offset=index % 60 + 1, limit=50)),
        ("bash", dict(command="python -m pytest tests/test_rows.py -q", description="Run focused tests")),
        ("read", dict(file_path="src/import.py", offset=10, limit=50)),
        ("edit", dict(file_path="src/rows.py", old_string="return row", new_string="return validate_row(row)")),
        ("read", dict(file_path="src/rows.py", offset=1, limit=50)),
    )[index % 7]


def history(ctx, sid):
    session = CurrentSession.create(sid, format_version=ctx.sessions.format_version,
                                    projections=ctx.sessions.messageProjections)
    source = dict(kind="model", provider="fixture", model="test-model")
    lines = "\n".join("%d\tdef process_%d(row): return validate(row, mapping=aliases)" % (i+1, i)
                      for i in range(30))
    for turn in range(1, TURNS + 1):
        session.append("turn/start", dict(turn=turn))
        session.append_user_message("第 %d 轮，复核表格导入、字段映射并运行相关测试。" % turn,
                                    message_id="u%d" % turn)
        for step in range(1, STEPS + 1):
            at = dict(turn=turn, step=step)
            session.append("step/start", at)
            index = (turn - 1) * STEPS + step
            parts = [dict(type="reasoning", text=("Review step %d. 分析导入时字段类型、索引和空值处理。" % index) * 6)]
            calls = []
            if step == STEPS:
                session.append("request/context", dict(at, provider="fixture", model="test-model", contextWindow=128000))
                text = "Audit assistant reply %d\n\n" % turn + "\n\n".join(
                    "### 模块 %d\n\n检查了 `normalize_row`、`validate_row` 和 **导出记录**。\n\n"
                    "- 核对字段\n- 空行与重复行\n- 未匹配记录\n\n"
                    "```python\ndef transform(row):\n    return validate_row(row)\n```" % n for n in range(6))
                parts.append(dict(type="text", text=text))
            else:
                if step % 3:
                    parts.append(dict(type="text", text="第 **%d** 步，已核对 `rows.py`。下面检查关联调用。"
                                      % index + ("\n\n- 字段顺序\n- 重复行" if step % 5 == 0 else "")))
                for n in range(2 if step % 4 == 0 else 1):
                    name, args = historical_call(index + n)
                    cid = "c%d-%d" % (index, n)
                    call = dict(name=name, arguments=json.dumps(args))
                    parts.append(dict(call, type="tool-call", id=cid))
                    calls.append(dict(call, callId=cid))
            session.append_assistant_message(dict(id="a%d" % index, role="assistant", source=source, content=parts),
                                             stream=[], **at)
            for call in calls:
                session.append("tool/call", dict(at, **call))
                cid, name = call["callId"], call["name"]
                text = lines if name == "read" else "5 passed" if name == "bash" else "src/rows.py: validate_row\n" * 16
                message = dict(id="result-" + cid, role="tool", toolCallId=cid, isError=False,
                               source=dict(kind="tool", callId=cid), content=[dict(type="text", text=text)])
                session.append("tool/result", dict(at, toolCallId=cid, name=name, message=message), surface_op="append")
            session.append("step/end", at)
        session.append("turn/end", dict(turn=turn, reason=dict(kind="completed")))
    return session.snapshot_events()


class MixedTurn:
    def __init__(self, out):
        self.out = out
        mode = (out / "scroll-mode").read_text(encoding="utf-8")
        self.combined = mode in FOLLOWUP_MODES
        self.set_mode(first_turn(mode))

    def set_mode(self, mode):
        self.mode = mode
        self.step = 0
        self.count = LIVE_CALLS if self.mode == "live" else REVIEW_FILES[self.mode]

    def tool(self):
        if self.mode == "live":
            return "read", dict(file_path="report.md", offset=self.step % 55 + 1, limit=10)
        size = 1400 if self.mode == "large" else 360 if self.step == 1 else 120
        content = "".join('entry_%d = normalize(row[%d], required=True, fallback="default_key")  # compare item %d\n'
                          % (i, i % 52, i) for i in range(size))
        return "write", dict(file_path="audit_%d.py" % self.step, content=content)

    async def stream(self, request):
        self.step += 1
        if self.mode == "live" and self.step in LIVE_STEPS:
            (self.out / ("step-%d" % self.step)).touch()
        for i, kind in enumerate(("reasoning", "text")):
            yield dict(type="block-start", index=i, blockType=kind)
            part = ("Check report row %d. " if i == 0 else "校验 **record-%d** 的返回结果和文件行号。") % self.step
            for _ in range(4):
                request["signal"].throwIfAborted()
                yield dict(type=kind + "-delta", index=i, text=part)
                await asyncio.sleep(.11 if self.mode == "live" and self.step >= 12 else .006)
            yield dict(type="block-end", index=i, block=dict(type=kind, text=part * 4))
        if self.step > self.count or (self.out / "stop").exists():
            yield dict(type="finish", reason=dict(kind="stop"))
            return
        name, args = self.tool()
        call = dict(type="tool-call", id="%s%d" % (name, self.step), name=name, arguments=json.dumps(args))
        yield dict(type="block-start", index=2, blockType="tool-call")
        yield dict(type="tool-call-delta", index=2, id=call["id"], name=name, argumentsDelta=call["arguments"])
        yield dict(type="block-end", index=2, block=call)
        yield dict(type="finish", reason=dict(kind="tool-calls"))

    async def run_turn(self, agent, number, start, receipt):
        while not (self.out / start).exists():
            if (self.out / "stop").exists():
                return
            await asyncio.sleep(.05)
        agent.followup(create_user_message(dict(content=[dict(type="text", text="Continue the audit.")],
                                                source=dict(kind="user"))))
        await agent.whenIdle()
        rows = [e for e in agent.session.events if e["data"].get("turn") == number]
        calls = [e["data"]["message"] for e in rows if e["type"] == "tool/result"]
        record = dict(last=rows[-1], calls=len(calls), errors=sum(bool(m.get("isError")) for m in calls),
                      changes=sum(e["type"] == "workspace/changes" for e in rows))
        tmp = self.out / "turn.tmp"
        tmp.write_text(json.dumps(record), encoding="utf-8")
        tmp.replace(self.out / receipt)

    async def run(self, agent):
        try:
            await self.run_turn(agent, TURNS + 1, "begin", "turn.json")
            if self.combined and not (self.out / "stop").exists():
                self.set_mode("live")
                await self.run_turn(agent, TURNS + 2, "begin-live", "live-turn.json")
        except Exception:
            (self.out / "turn-error.txt").write_text(traceback.format_exc(), encoding="utf-8")
