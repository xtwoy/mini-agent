import asyncio
import json

import pytest

from app.common.primitives import uid
from app.llm.demo import call
from app.llm.parser import parse


@pytest.mark.parametrize(
    "question,expected",
    [
        ("搜索 agent", "工具"),
        ("计算 (3+4)*2", "14"),
        ("广州天气", "小雨"),
        ("查看待办", "暂无"),
        ("我叫小明", "小明"),
        ("你好", "离线演示"),
    ],
)
async def test_demo(agent, sid, question, expected):
    assert expected in (await agent.chat(sid, uid(), question))["answer"]


@pytest.mark.parametrize(
    "expr", ["1/0", "open('x')", "2**100000", "True", "x", "1e999", "()", "3+"]
)
async def test_invalid_calculation(agent, sid, expr, script):
    script(call("calculator", expression=expr), {"content": "请重试"})
    r = await agent.chat(sid, uid(), expr)
    assert "error" in json.loads(r["messages"][2]["content"])


async def test_weather_todo(agent, sid):
    r = await agent.chat(sid, uid(), "广州明天天气，如果下雨帮我添加带伞待办")
    assert [e["tool"] for e in r["trace"] if e["event"] == "call"] == ["weather", "todo"]
    assert "明天带伞" in r["answer"]
    for q, expected in [
        ("完成 1", "已完成"),
        ("查看待办", "已完成"),
    ]:
        assert expected in (await agent.chat(sid, uid(), q))["answer"]

    proposal = await agent.chat(sid, uid(), "删除 1")
    assert proposal["state"] == "pending"
    assert "已删除" in (await agent.confirm(sid, proposal["id"], True))["answer"]
    assert "暂无" in (await agent.chat(sid, uid(), "查看待办"))["answer"]


async def test_no_rain(agent, sid):
    await agent.chat(sid, uid(), "厦门天气，如果下雨帮我添加带伞待办")
    assert not agent.store.todos(sid)


async def test_followup_and_isolation(agent, sid):
    second = agent.store.create("alice", "two")
    await agent.chat(sid, uid(), "我叫小雨")
    await agent.chat(second, uid(), "我叫小王")
    assert "小雨" in (await agent.chat(sid, uid(), "我叫什么"))["answer"]
    assert "小王" in (await agent.chat(second, uid(), "我叫什么"))["answer"]
    await agent.chat(sid, uid(), "添加待办 写周报")
    assert not agent.store.todos(second)
    assert "未找到" in (await agent.chat(second, uid(), "删除 1"))["answer"]
    assert agent.store.todos(sid)
    await agent.chat(second, uid(), "计算 3+4")
    assert "35" in (await agent.chat(second, uid(), "再乘5"))["answer"]


async def test_compression(agent, sid):
    agent.budget = 3000
    await agent.chat(sid, uid(), "我叫小林")
    for _ in range(15):
        await agent.chat(sid, uid(), "计算 4+8")
    r = await agent.chat(sid, uid(), "我叫什么")
    ctx = r["context"]
    assert (
        ctx["covered"] > 0
        and "小林" in r["answer"]
        and ctx["input_tokens"] + ctx["reserve"] <= agent.budget
    )
    pending = set()
    for msg in ctx["messages"]:
        if msg["role"] == "tool":
            pending.remove(msg["tool_call_id"])
        else:
            assert not pending
            pending.update(c["id"] for c in msg.get("tool_calls", []))
    assert not pending


async def test_budget(agent, sid):
    agent.budget = 100
    assert "预算" in (await agent.chat(sid, uid(), "hi"))["answer"]


async def test_multi_calls(agent, sid, script):
    a = call("weather", city="广州")
    a["tool_calls"] += call("calculator", expression="2+2")["tool_calls"]
    model = script(
        a, {"content": "done", "reasoning_content": "private", "decision_summary": "已查询"}
    )
    r = await agent.chat(sid, uid(), "test")
    assert [m["tool_call_id"] for m in r["messages"] if m["role"] == "tool"] == [
        c["id"] for c in a["tool_calls"]
    ]
    assert len(model.seen[0][1]) == 5
    assert "private" not in str(r) and "已查询" in str(r)


async def test_bad_arguments_repair(agent, sid, script):
    a = call("calculator")
    a["tool_calls"][0]["function"]["arguments"] = "{"
    script(
        a,
        call("missing"),
        call("todo", action="create", title="a", sid="foreign"),
        call("calculator", expression="3+3"),
        {"content": "6"},
    )
    r = await agent.chat(sid, uid(), "test")
    assert r["state"] == "rejected" and not agent.store.todos(sid)
    assert any(e["event"] == "result" and e["result"] == {"value": 6} for e in r["trace"])
    assert sum("error" in m["content"] for m in r["messages"] if m["role"] == "tool") == 3


@pytest.mark.parametrize("msg", [None, {}, {"tool_calls": [{}]}, {"content": True}])
def test_bad_response(msg):
    with pytest.raises(ValueError):
        parse(msg)


async def test_model_retry(agent, sid, script):
    script(TimeoutError(), {}, {"content": "ok"})
    assert (await agent.chat(sid, uid(), "hi"))["answer"] == "ok"


async def test_model_failure(agent, sid, script):
    script(None, None, None)
    assert (await agent.chat(sid, uid(), "hi"))["state"] == "error"


@pytest.mark.parametrize("limit", [2, 8])
async def test_limits(agent, sid, script, limit):
    agent.steps = limit
    script(*[call("weather", city="广州") for _ in range(3)])
    r = await agent.chat(sid, uid(), "hi")
    assert r["state"] == "limited" and len(agent.model.seen) == min(limit, 3)


async def test_concurrency(agent, sid):
    active = set()
    both = asyncio.Event()

    async def reply(messages, tools):
        key = messages[-1]["content"]
        assert key not in active
        active.add(key)
        if len(active) == 2:
            both.set()
        await asyncio.wait_for(both.wait(), 1)
        active.remove(key)
        return {"content": "ok"}

    agent.model.reply = reply
    other = agent.store.create("alice", "two")
    result = await asyncio.gather(*(agent.chat(s, uid(), s) for s in (sid, sid, other)))
    assert all(r["state"] == "done" for r in result)


async def test_deadline(agent, sid):
    agent.timeout = 0.01
    agent.model.reply = lambda *a: asyncio.sleep(1)
    assert "超时" in (await agent.chat(sid, uid(), "hi"))["answer"]


async def test_truncate(agent, sid):
    agent.tools["search"].fn = lambda e, a: {"hits": ["x" * 5000]}
    r = await agent.chat(sid, uid(), "搜索 a")
    assert json.loads(r["messages"][2]["content"])["truncated"]


def test_duplicate_registration(agent):
    with pytest.raises(ValueError):
        agent.tools.register("weather", "", None, None, None)


async def test_read_exhausted(agent, sid):
    def fail(*args):
        raise TimeoutError()

    agent.tools["weather"].fn = fail
    r = await agent.chat(sid, uid(), "广州天气")
    assert "暂不可用" in r["answer"]
    assert sum(e["event"] == "attempt" for e in r["trace"]) == 3


async def test_error_after_write(agent, sid, script):
    script(call("todo", action="create", title="写周报"), None, None, None)
    r = await agent.chat(sid, uid(), "添加待办 写周报")
    assert r["state"] == "error" and "写周报" in r["answer"]
    assert r["planned_op"] == agent.store.receipt(r["id"])["id"]


async def test_tool_exception(agent, sid):
    def fail(*args):
        raise RuntimeError("sensitive internal message")

    agent.tools["weather"].fn = fail
    r = await agent.chat(sid, uid(), "广州天气")
    assert "工具异常" in r["answer"] and "sensitive" not in str(r)
