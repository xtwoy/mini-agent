import asyncio
import json
import time
from weakref import WeakValueDictionary

import httpx

from app.common.primitives import dump, uid
from app.context.builder import BudgetError, build, size
from app.context.memory import MemoryPolicy, RollingMemory
from app.context.tokens import encoder
from app.llm.parser import parse
from app.runtime.dispatch import dispatch
from app.runtime.recovery import replay
from app.tools import todo
from app.tools.catalog import registry
from app.tools.executor import Executor


class Agent:
    def __init__(
        self, store, model, steps=8, budget=8192, timeout=90, memory: MemoryPolicy | None = None
    ):
        self.store, self.model = store, model
        encoder()
        self.memory = memory if memory is not None else RollingMemory()
        self.tools = registry()
        self.steps, self.budget, self.timeout = steps, budget, timeout
        self.locks = WeakValueDictionary()

    async def decide(self, messages, specs, log):
        for i in range(3):
            try:
                raw = await asyncio.wait_for(self.model.reply(messages, specs), 30)
                result = parse(raw)
                usage = raw.get("_usage")
                if isinstance(usage, dict):
                    counts = {
                        k: v
                        for k, v in usage.items()
                        if k in ("prompt_tokens", "completion_tokens", "total_tokens")
                        and type(v) is int
                        and v >= 0
                    }
                    if counts:
                        log("usage", **counts)
                return result
            except httpx.HTTPStatusError as e:
                if e.response.status_code not in (408, 429, 500, 502, 503, 504):
                    raise
            except (ValueError, TimeoutError, httpx.TransportError):
                pass
            if i < 2:
                log("model_retry", number=i + 2)
                await asyncio.sleep(0.05 * 2**i)
        raise ValueError("模型响应无效或无法连接")

    async def confirm(self, sid, run, approve):
        async with self.locks.setdefault(sid, asyncio.Lock()):
            return await asyncio.to_thread(todo.resolve, self.store, sid, run, approve)

    async def chat(self, sid, request, prompt, *, on_event=None):
        async with self.locks.setdefault(sid, asyncio.Lock()):
            old = await asyncio.to_thread(self.store.get_run, sid, request)
            if old:
                return await asyncio.to_thread(replay, self.store, old, prompt)
            run = uid()
            await asyncio.to_thread(
                self.store.execute,
                "INSERT INTO runs(id,sid,request,prompt,state) VALUES(?,?,?,?,'running')",
                run,
                sid,
                request,
                prompt,
            )
            start = time.monotonic()
            trace = []

            def log(event, **details):
                trace.append(
                    {
                        "event": event,
                        "at_ms": round(1000 * (time.monotonic() - start), 1),
                        **details,
                    }
                )

                if on_event is not None:
                    on_event(trace[-1])

            executor = Executor(self.store, sid, run, self.tools, log)
            messages = [{"role": "user", "content": prompt}]
            context = {}
            state = "error"
            try:
                async with asyncio.timeout(self.timeout):
                    state, answer = await self.loop(messages, executor, context, log)
            except BudgetError:
                answer = "本轮上下文超过预算，请缩短输入或拆分任务。"
            except TimeoutError:
                if executor.op and not await asyncio.to_thread(self.store.receipt, run):
                    state = "unknown"
                answer = "运行超时，请核实待办状态。"
            except (ValueError, httpx.HTTPError) as e:
                log("model_error", kind=type(e).__name__)
                answer = "模型调用失败，请检查模型配置或稍后重试。"
            if state not in ("done", "conflict", "pending"):
                receipt = await asyncio.to_thread(self.store.receipt, run)
                if receipt:
                    result = json.loads(receipt["result"])
                    if "error" in result:
                        state, answer = "conflict", result["error"]
                    else:
                        answer += " 已提交的操作回执 " + receipt["result"]
            log("finish", state=state)
            await asyncio.to_thread(
                self.store.execute,
                "UPDATE runs SET state=?,answer=?,messages=?,trace=?,context=? WHERE id=?",
                state,
                answer,
                dump(messages),
                dump(trace),
                dump(context),
                run,
            )
            return await asyncio.to_thread(self.store.get_run, sid, request)

    async def loop(self, current, executor, context, log):
        specs = self.tools.specs()
        repeated = {}
        for step in range(1, self.steps + 1):
            messages, info = await asyncio.to_thread(
                build, self.store, executor.sid, specs, current, self.budget, self.memory
            )
            context.update(info, messages=messages)
            log(
                "context",
                step=step,
                input_tokens=info["input_tokens"],
                bytes=info["bytes"],
                covered=info["covered"],
            )
            msg, summary = await self.decide(messages, specs, log)
            calls = msg.get("tool_calls", [])
            log("decision", step=step, calls=len(calls), summary=summary)
            current.append(msg)
            if not calls:
                if executor.rejected_action:
                    return "rejected", "待办操作参数无效，该次写入未执行。请核对操作、数量或编号。"
                return "done", msg["content"]
            for c in calls:
                f = c["function"]
                name = f["name"]
                log("call", tool=name, call_id=c["id"], arguments=f["arguments"])

            async for c, out in dispatch(executor, calls):
                f = c["function"]
                name = f["name"]
                if size(out) > 3000 and not (name == "todo" and "results" in out):
                    out = {"truncated": True, "preview": dump(out)[:700]}
                log("result", tool=name, result=out)
                current.append({"role": "tool", "tool_call_id": c["id"], "content": dump(out)})
                if out.get("code") == "confirmation":
                    return "pending", out["message"]
                if out.get("code") in ("not_found", "version_conflict"):
                    return "conflict", out["error"]
                if out.get("code") == "write_conflict":
                    return "limited", out["error"]
                if executor.uncertain:
                    return "unknown", "写操作结果未知，已停止自动重试，请核实待办状态。"
                key = (name, f["arguments"], dump(out))
                repeated[key] = repeated.get(key, 0) + 1
                if repeated[key] >= 3:
                    return "limited", "检测到重复调用，已停止。"
        return "limited", "达到最大执行步数，已停止。"
