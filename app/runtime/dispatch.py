"""Group sibling writes, and overlap independent reads without crossing a write."""

import asyncio
import json

from app.common.primitives import dump
from app.tools.registry import Policy


def action(c):
    f = c["function"]
    if f["name"] != "todo":
        return None
    try:
        data = json.loads(f["arguments"])
        return data.get("action") if isinstance(data, dict) else None
    except (ValueError, RecursionError):
        return None


async def dispatch(executor, calls):
    writes = [c for c in calls if c["function"]["name"] == "todo" and action(c) != "list"]
    if len(writes) > 1:
        if any(action(c) not in ("create", "set_status") for c in writes):
            yield (
                writes[0],
                {
                    "code": "write_conflict",
                    "error": "本组未执行，请将删除单独提交，批量操作只支持创建和更新。",
                },
            )
            return
        items = [json.loads(c["function"]["arguments"]) for c in writes]
    else:
        writes = []

    async def invoke(c):
        f = c["function"]
        return await executor.call(f["name"], f["arguments"])

    def readonly(c):
        t = executor.tools.get(c["function"]["name"])
        return t and (t.policy == Policy.READ or action(c) == "list")

    i = 0
    grouped = {}
    while i < len(calls):
        c = calls[i]
        if readonly(c):
            j = i + 1
            while j < len(calls) and readonly(calls[j]):
                j += 1
            results = await asyncio.gather(*(invoke(x) for x in calls[i:j]))
            for pair in zip(calls[i:j], results, strict=True):
                yield pair
            i = j
            continue
        if c in writes:
            if not grouped:
                try:
                    raw = dump({"action": "batch", "items": items})
                except (ValueError, RecursionError):
                    raw = '{"action":"batch"}'
                response = await executor.call("todo", raw)
                grouped = {
                    w["id"]: r
                    for w, r in zip(
                        writes, response.get("results", [response] * len(writes)), strict=True
                    )
                }
            yield c, grouped[c["id"]]
        else:
            yield c, await invoke(c)
        i += 1
