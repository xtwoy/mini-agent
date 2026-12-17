"""Small, deliberately constrained grammar for the offline demo."""

import json
import re

from app.tools.todo import LABELS


def plan(q, history, call):
    parts = [
        re.sub(r"^\d+[、.．)]\s*", "", x.strip()) for x in re.split(r"[；;\n]+", q) if x.strip()
    ]
    if len(parts) < 2:
        return None

    def say(content):
        return {"content": content}

    if len(parts) > 6:
        return say("每批最多 6 项，请拆分。")
    results = [json.loads(m["content"]) for m in history if m["role"] == "tool"]
    if results and any("todos" not in r for r in results):
        lines = []
        for r in results:
            if "error" in r:
                lines.append(r["error"])
            elif "value" in r:
                lines.append(f"计算结果为 {r['value']}")
            elif "weather" in r:
                lines.append(f"模拟天气 · {r['city']}{r['day']}{r['weather']}")
            elif "hits" in r:
                lines.append(
                    f"模拟检索「{r['query']}」 · " + (" ".join(r["hits"]) or "没有匹配资料")
                )
            elif "results" in r:
                for item in r["results"]:
                    if "created" in item:
                        lines.append(f"已创建「{item['title']}」 #{item['created'][0]}")
                    else:
                        lines.append(f"#{item['id']} {LABELS[item['status']]}")
        return say("\n".join(lines) or "请查看执行轨迹。")
    reads = []
    items = []
    for text in parts:
        if m := re.fullmatch(r"计算([0-9 .+*/%()\-]+)", text):
            reads.append(call("calculator", expression=m[1].strip()))
            continue
        if m := re.fullmatch(r"(广州|厦门|北京|上海|深圳)(今天|明天)?天气", text):
            reads.append(call("weather", city=m[1], day=m[2] or "今天"))
            continue
        if m := re.fullmatch(r"搜索\s*(.+)", text):
            reads.append(call("search", query=m[1]))
            continue
        if m := re.fullmatch(r"(?:来一个|(?:添加|新建|创建)(?:待办)?)[ ：:]*([^？?]+)", text):
            items.append({"action": "create", "title": m[1]})
            continue
        m = re.fullmatch(r"(完成|取消|开始)\s*#?(\d+)", text)
        if m:
            verb, target = m[1], int(m[2])
        else:
            m = re.fullmatch(r"(.+?)(?:那个|记为|标为|标记为)?(取消|完成|开始)", text)
            if not m or re.search("不|别|无需|禁止|[?？]", text):
                return say("未执行。请逐行填写「创建待办 标题」「取消 1」或「完成 2」。")
            if not results or results[-1].get("next_after"):
                if len(results) >= 5:
                    return say("待办较多，请直接指定编号。")
                return call(
                    "todo", action="list", after=results[-1]["next_after"] if results else 0
                )
            matches = [t["id"] for r in results for t in r["todos"] if m[1].strip() in t["title"]]
            if len(matches) != 1:
                return say(f"未执行。无法唯一确定「{m[1]}」，请指定待办编号。")
            verb, target = m[2], matches[0]
        items.append(
            {
                "action": "set_status",
                "id": target,
                "status": {"取消": "cancelled", "完成": "completed", "开始": "in_progress"}[verb],
            }
        )
    if items:
        reads.append(call("todo", action="batch", items=items))
    return {"tool_calls": [r["tool_calls"][0] for r in reads]}
