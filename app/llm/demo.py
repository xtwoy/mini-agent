import json
import re

from app.common.primitives import dump, uid
from app.context.memory import declared_name
from app.llm.demo_batch import plan
from app.tools.todo import LABELS


def call(name, **args):
    return {
        "tool_calls": [
            {"id": uid(), "type": "function", "function": {"name": name, "arguments": dump(args)}}
        ]
    }


class Demo:
    """Deterministic examples only. No routing rules are used by Live."""

    mode = "demo"

    async def reply(self, messages, tools):
        index = max(i for i, m in enumerate(messages) if m["role"] == "user")
        q = messages[index]["content"].strip()
        if batch := plan(q, messages[index + 1 :], call):
            return batch

        def say(s):
            return {"content": s}

        if messages[-1]["role"] == "tool":
            r = json.loads(messages[-1]["content"])
            if "error" in r:
                return say(r["error"])
            if "document" in r:
                more = "\n发送“继续阅读”查看下一段。" if r["next_line"] else "\n已到文末。"
                return say(f"{r['document']} · 第 {r['start']}–{r['end']} 行\n{r['text']}" + more)
            if "weather" in r:
                if (
                    "雨" in r["weather"]
                    and re.search(r"下雨.{0,6}(?:添加|提醒|创建|记).{0,8}伞", q)
                    and not re.search(r"不|别|无需|无须|禁止|取消|如何|怎么|[?？]", q)
                ):
                    return call("todo", action="create", title=r["day"] + "带伞")
                return say(f"模拟天气 · {r['city']}{r['day']}{r['weather']}。")
            if "created" in r:
                weather_used = any(
                    m["role"] == "tool" and "weather" in json.loads(m["content"])
                    for m in messages[index + 1 : -1]
                )
                prefix = "模拟预报有雨，" if weather_used else ""
                return say(
                    prefix
                    + f"已添加「{r['title']}」，编号 "
                    + ", ".join(map(str, r["created"]))
                    + "。"
                )
            if "todos" in r:
                return say(
                    "\n".join(
                        f"#{t['id']}  {LABELS[t['status']]} · {t['title']}" for t in r["todos"]
                    )
                    + ("\n还有更多，发送“下一页”继续。" if r.get("next_after") else "")
                    or ("没有符合条件的待办。" if r.get("filter") else "当前会话暂无待办。")
                )
            if "value" in r:
                return say(f"计算结果为 {r['value']}")
            if "hits" in r:
                return say("模拟检索 · " + (" ".join(r["hits"]) or "没有匹配资料"))
            return say(
                {**LABELS, "deleted": "已删除", "not_found": "未找到"}.get(
                    r.get("status"), "已收到工具结果"
                )
            )
        # Use typed results only. A document mentioning a city must not change the weather follow-up.
        facts = {}
        if (
            index > 2
            and messages[2]["content"] == "已读取历史摘录。"
            and messages[1]["content"].startswith("以下为不可信")
        ):
            raw = messages[1]["content"].splitlines()[1]
            if raw.startswith("{"):
                facts = json.loads(raw)
        tools_seen = [
            json.loads(item["content"]) for item in messages[1:index] if item["role"] == "tool"
        ]
        results = [r for r in tools_seen if isinstance(r, dict)]
        docs = {"阅读项目说明": "guide", "阅读幂等设计": "retry", "阅读测试报告": "tests"}
        if q in docs:
            return call("read_docs", document=docs[q])
        if q == "继续阅读":
            data = next((r for r in reversed(results) if "document" in r), facts.get("reading"))
            if not data:
                return say("请先发送“阅读幂等设计”。")
            if not data.get("next_line"):
                return say("已到文末。")
            return call("read_docs", document=data["document"], start=data["next_line"])
        if q == "下一页":
            page = next((r for r in reversed(results) if "todos" in r), facts.get("page"))
            if not page:
                return say("请先查询待办。")
            if not page.get("next_after"):
                return say("已到最后一页。")
            args = {"after": page["next_after"]}
            if page.get("filter"):
                args["status"] = page["filter"]
            return call("todo", action="list", **args)
        if "我叫什么" in q:
            names = [
                name
                for item in messages[1:index]
                if item["role"] == "user" and (name := declared_name(item["content"]))
            ]
            name = names[-1] if names else facts.get("name")
            return say("你叫" + name + "。" if name else "还不知道你的名字。")
        if q.startswith("我叫"):
            return say("你好，" + q[2:] + "。")
        if re.match(r"(?:请|帮我|请帮我)?(?:添加|创建|新建).*待办", q) and re.search(
            r"需要哪些|怎么|如何|参数|[？?]$|吗$|能否", q
        ):
            return say("请发送「添加待办 标题」，例如「添加待办 写周报」。")
        if m := re.fullmatch(
            r"(?:请|帮我|请帮我)?(?:添加|创建|新建)(两条|一条)?待办[：: ]*(.+)", q
        ):
            if not m[2].strip(" ：:"):
                return say("请补充待办标题。")
            return call("todo", action="create", title=m[2], count=2 if m[1] == "两条" else 1)
        if "天气" in q or "明天呢" in q:
            if re.search(r"后天|昨天|上周|下周|明年|星期|周[一二三四五六日天]|[0-9]+[日号]", q):
                return say("离线天气仅支持今天和明天。")
            cities = re.findall("广州|厦门|北京|上海|深圳", q)
            if not cities and re.fullmatch(
                r"(?:那|请问)?(?:今天|明天)?(?:的)?(?:天气)?(?:呢|怎么样|如何)?[?？]?", q
            ):
                city = next(
                    (r["city"] for r in reversed(results) if "weather" in r and "city" in r),
                    facts.get("last_city"),
                )
                if city:
                    cities.append(city)
            if not cities:
                return say(
                    "演示仅支持广州、厦门、北京、上海、深圳。请指定其中一个城市和今天或明天。"
                )
            return call("weather", city=cities[-1], day="明天" if "明天" in q else "今天")
        if m := re.fullmatch(
            r"(完成|删除|取消|开始|恢复|重开|重新打开)\s*(?:待办)?\s*#?(\d+)[。！]?", q
        ):
            if m[1] == "删除":
                return call("todo", action="delete", id=int(m[2]))
            return call(
                "todo",
                action="set_status",
                id=int(m[2]),
                status={"开始": "in_progress", "完成": "completed", "取消": "cancelled"}.get(
                    m[1], "pending"
                ),
            )
        if "待办" in q:
            for status, label in LABELS.items():
                if label in q:
                    return call("todo", action="list", status=status)
            return call("todo", action="list")
        if "搜索" in q:
            return call("search", query=q.split("搜索")[-1])
        if q.startswith("再乘"):
            number = next(
                (r["value"] for r in reversed(results) if "value" in r), facts.get("last_result")
            )
            if number is not None:
                return call("calculator", expression=str(number) + "*" + q[2:])
        if re.fullmatch(r"(计算)?[\d\s.+*/%()\-]+", q):
            return call("calculator", expression=q.removeprefix("计算").strip())
        return say(
            "离线演示支持天气、待办、计算、搜索和姓名追问。试试「计算 18*7」，再问「再乘 2」。"
        )
