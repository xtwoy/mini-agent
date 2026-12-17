import asyncio
import json
import threading

import pytest

from app.common.primitives import uid
from app.llm.demo import call
from app.tools import todo

PROMPT = "1、来一个：写论文；\n2、吃烧烤那个取消\n3、买奶茶记为完成"


def group(*calls):
    return {"tool_calls": [c["tool_calls"][0] for c in calls]}


async def test_screenshot(agent, sid):
    await agent.chat(sid, uid(), "创建待办 下雨吃烧烤")
    await agent.chat(sid, uid(), "创建待办 买奶茶")
    results = await asyncio.gather(*(agent.chat(sid, "request", PROMPT) for _ in range(3)))
    assert all(
        r["state"] == "done"
        and "写论文" in r["answer"]
        and "已取消" in r["answer"]
        and "已完成" in r["answer"]
        for r in results
    )
    assert len({r["id"] for r in results}) == 1
    assert [(t["title"], t["status"]) for t in agent.store.todos(sid)] == [
        ("下雨吃烧烤", "cancelled"),
        ("买奶茶", "completed"),
        ("写论文", "pending"),
    ]
    assert len(json.loads(agent.store.receipt(results[0]["id"])["result"])["results"]) == 3


async def test_siblings(agent, sid, script):
    await agent.chat(sid, uid(), "创建待办 旧")
    plan = group(
        call("todo", action="create", title="A", count=2),
        call("todo", action="set_status", id=1, status="completed"),
        call("todo", action="create", title="B"),
        call("todo", action="list"),
    )
    script(plan, {"content": "ok"})
    r = await agent.chat(sid, uid(), "完成1，创建两份A和一份B，查看待办")
    assert r["state"] == "done"
    assert [m["tool_call_id"] for m in r["messages"][2:-1]] == [c["id"] for c in plan["tool_calls"]]
    assert [t["title"] for t in json.loads(r["messages"][-2]["content"])["todos"]] == [
        "旧",
        "A",
        "A",
        "B",
    ]


async def test_missing_and_foreign(agent, sid):
    other = agent.store.create("bob", "two")
    await agent.chat(other, uid(), "创建待办 外部")
    for target in (1, 999):
        r = await agent.chat(sid, uid(), f"创建待办 写论文；完成 {target}")
        assert r["state"] == "conflict" and not agent.store.todos(sid)
    assert agent.store.todos(other)[0]["status"] == "pending"


async def test_ambiguous(agent, sid):
    await agent.chat(sid, uid(), "创建两条待办 买奶茶")
    r = await agent.chat(sid, uid(), PROMPT.replace("吃烧烤", "买奶茶"))
    assert "无法唯一" in r["answer"] and len(agent.store.todos(sid)) == 2


async def test_rollback(agent, sid):
    agent.store.execute(
        "CREATE TRIGGER fail BEFORE INSERT ON todos WHEN NEW.title='B' BEGIN SELECT RAISE(ABORT,'fail'); END"
    )
    r = await agent.chat(sid, uid(), "创建待办 A；创建待办 B")
    assert (
        r["state"] == "unknown" and not agent.store.todos(sid) and not agent.store.receipt(r["id"])
    )


async def test_version(agent, sid, monkeypatch):
    await agent.chat(sid, uid(), "创建待办 旧")

    def race(e, a):
        e.store.execute("UPDATE todos SET version=version+1 WHERE id=1")
        return todo.execute(e, a)

    monkeypatch.setattr(agent.tools["todo"], "fn", race)
    r = await agent.chat(sid, uid(), "创建待办 新；完成 1")
    assert r["state"] == "conflict" and len(agent.store.todos(sid)) == 1
    assert agent.store.todos(sid)[0]["status"] == "pending"


@pytest.mark.parametrize(
    "extra",
    [
        {"action": "delete", "id": 1},
        {"action": "create", "title": "A"},
        {"action": "set_status", "id": 1},
    ],
)
async def test_bad_group(agent, sid, script, extra):
    await agent.chat(sid, uid(), "创建待办 旧")
    script(
        group(call("todo", action="create", title="A"), call("todo", **extra)), {"content": "ok"}
    )
    r = await agent.chat(sid, uid(), "test")
    assert r["state"] in ("rejected", "limited") and len(agent.store.todos(sid)) == 1


async def test_parallel(agent, sid, script):
    barrier = threading.Barrier(2, timeout=2)

    def wait(e, a):
        barrier.wait()
        return a

    for name in ("weather", "calculator"):
        agent.tools[name].fn = wait
    script(
        group(call("weather", city="广州"), call("calculator", expression="1+1")), {"content": "ok"}
    )
    r = await agent.chat(sid, uid(), "天气和计算")
    assert [json.loads(m["content"]) for m in r["messages"][2:-1]] == [
        {"city": "广州", "day": "今天"},
        {"expression": "1+1"},
    ]


async def test_mixed_demo(agent, sid):
    r = await agent.chat(sid, uid(), "广州天气；计算 6*7；搜索 幂等；创建待办 看书；创建待办 写作")
    assert all(x in r["answer"] for x in ["小雨", "42", "幂等", "看书", "写作"])
    assert len(agent.store.todos(sid)) == 2


async def test_batch_lost_response(agent, sid, monkeypatch):
    def lost(e, a):
        todo.execute(e, a)
        raise TimeoutError

    monkeypatch.setattr(agent.tools["todo"], "fn", lost)
    r = await agent.chat(sid, uid(), "创建待办 甲；创建待办 乙")
    assert r["state"] == "done" and len(agent.store.todos(sid)) == 2
    assert [e["event"] for e in r["trace"]].count("recovered") == 1
