import asyncio
import json
import time
from collections.abc import Callable
from dataclasses import dataclass

from pydantic import ValidationError

from app.common.primitives import Conflict, dump, uid
from app.storage.repository import Store
from app.tools.registry import Policy, Registry


@dataclass
class Executor:
    store: Store
    sid: str
    run: str
    tools: Registry
    log: Callable
    op: str = ""
    signature: str = ""
    uncertain: bool = False
    rejected_action: str | None = None

    def invoke(self, t, args, policy):
        result = t.fn(self, args)
        if not isinstance(result, dict):
            raise TypeError("工具必须返回对象")
        # External effects cannot join SQLite. Retain the successful response before returning.
        if policy != Policy.READ and not self.store.receipt(self.run):
            self.store.write(self.sid, self.run, self.op, t.name, args, lambda *_: result)
        return result

    async def call(self, name, raw):
        t = self.tools.get(name)
        if not t:
            return {"error": "工具未注册"}
        try:
            args = t.schema.model_validate_json(raw).model_dump(exclude_none=True)
        except ValidationError as exc:
            if name == "todo":
                try:
                    data = json.loads(raw)
                except (ValueError, RecursionError):
                    data = {}
                action = data.get("action") if isinstance(data, dict) else None
                if action != "list":
                    self.rejected_action = (
                        action
                        if action in ("create", "delete", "set_status", "batch")
                        else "unknown"
                    )
            return {"error": "参数无效", "fields": [str(x["loc"]) for x in exc.errors()[:5]]}
        policy = t.policy(args) if callable(t.policy) else t.policy
        if policy != Policy.READ:
            if name == "todo" and self.rejected_action not in (None, "unknown", args.get("action")):
                return {"error": "请先修正原待办操作的参数"}
            if name == "todo":
                self.rejected_action = None
            signature = name + dump(args)
            if self.signature and self.signature != signature:
                return {
                    "code": "write_conflict",
                    "error": "当前写入计划已固定，无法追加操作。请核对原回执。",
                }
            if self.uncertain:
                return {"error": "结果未知，禁止重复提交"}
            if not self.op:
                self.op = uid()
                await asyncio.to_thread(
                    self.store.execute,
                    "UPDATE runs SET planned_op=?,signature=? WHERE id=?",
                    self.op,
                    signature,
                    self.run,
                )
            self.signature = signature
            if receipt := await asyncio.to_thread(self.store.receipt, self.run):
                self.log("replay", operation=self.op)
                return json.loads(receipt["result"])
            if t.prepare:
                outcome = await asyncio.to_thread(t.prepare, self, args)
                if outcome:
                    return outcome
        for i in range(t.retries + 1):
            start = time.monotonic()
            self.log(
                "attempt",
                tool=name,
                policy=policy,
                action=args.get("action"),
                attempt=uid(),
                number=i + 1,
                operation=self.op if policy != Policy.READ else None,
            )
            try:
                return await asyncio.wait_for(
                    asyncio.to_thread(self.invoke, t, args, policy), t.timeout
                )
            except (TimeoutError, ConnectionError):
                self.log("uncertain", tool=name)
                if policy != Policy.READ:
                    if receipt := await asyncio.to_thread(self.store.receipt, self.run):
                        self.log("recovered", operation=self.op)
                        return json.loads(receipt["result"])
                    if policy == Policy.UNSAFE or i == t.retries:
                        self.uncertain = True
                        return {"error": "执行结果未知，需核实"}
            except (Conflict, ValueError, SyntaxError, ArithmeticError):
                if policy != Policy.READ:
                    self.uncertain = True
                    return {"error": "无法确定写入结果"}
                return {"error": "操作冲突或表达式无效"}
            except Exception:
                self.uncertain = policy != Policy.READ
                return {"error": "工具异常，请核实执行结果"}
            finally:
                self.log("duration", ms=round((time.monotonic() - start) * 1000, 1))
            if i < t.retries:
                await asyncio.sleep(0.05 * 2**i)
        return {"error": "工具暂不可用"}
