import sqlite3

import pytest

from app.common.primitives import uid
from app.llm.demo import call
from app.storage.repository import Store


def test_contract(agent):
    specs = {s["function"]["name"]: s["function"]["parameters"] for s in agent.tools.specs()}
    assert set(specs) == {"weather", "search", "calculator", "todo", "read_docs"}
    assert specs["todo"]["required"] == ["action"]
    assert set(specs["todo"]["properties"]["action"]["enum"]) == {
        "batch",
        "create",
        "list",
        "set_status",
        "delete",
    }


async def test_lifecycle(agent, sid):
    async def send(text):
        return (await agent.chat(sid, uid(), text))["answer"]

    await send("创建一条待办 开会")
    await send("创建待办 写周报")
    for cmd, label, state in [
        ("开始", "进行中", "in_progress"),
        ("取消", "已取消", "cancelled"),
        ("恢复", "待处理", "pending"),
        ("完成", "已完成", "completed"),
        ("完成", "已完成", "completed"),
        ("重开", "待处理", "pending"),
    ]:
        assert label in await send(cmd + " 1")
        assert agent.store.todos(sid)[0]["status"] == state
        filtered = await send("查看" + label + "的待办")
        assert "开会" in filtered and ("写周报" in filtered) == (state == "pending")
    proposal = await agent.chat(sid, uid(), "删除 1")
    assert "已删除" in (await agent.confirm(sid, proposal["id"], True))["answer"]
    assert "未找到" in await send("恢复 1")


async def test_per_action_policy(agent, sid, script):
    script(
        call("todo", action="list"),
        call("todo", action="create", title="面试"),
        call("todo", action="list"),
        {"content": "ok"},
    )
    r = await agent.chat(sid, uid(), "先看再加，最后再查")
    assert [e["policy"] for e in r["trace"] if e["event"] == "attempt"] == [
        "read_only",
        "keyed",
        "read_only",
    ]
    script(
        call("todo", action="set_status", id=1, status="cancelled"),
        call("todo", action="delete", id=1),
        {"content": "ok"},
    )
    r = await agent.chat(sid, uid(), "取消")
    assert [e["policy"] for e in r["trace"] if e["event"] == "attempt"] == ["idempotent"]
    assert agent.store.todos(sid)[0]["status"] == "cancelled"


@pytest.mark.parametrize(
    "args",
    [
        {},
        {"action": "complete"},
        {"action": "list", "id": 1},
        {"action": "delete"},
        {"action": "set_status", "id": 1},
        {"action": "set_status", "status": "new", "id": 1},
        {"action": "create", "title": " "},
        {"action": "create", "count": 3},
        {"action": "delete", "id": 1, "title": "a"},
    ],
)
async def test_invalid_action(agent, sid, script, args):
    script(call("todo", **args), {"content": "请修正参数"})
    r = await agent.chat(sid, uid(), "test")
    assert not r["planned_op"]
    assert "参数无效" in r["messages"][2]["content"]


def test_upgrade(tmp_path):
    path = tmp_path / "v1.db"
    with sqlite3.connect(path) as db:
        db.executescript("""CREATE TABLE todos(id INTEGER PRIMARY KEY,sid TEXT,title TEXT,done INTEGER DEFAULT 0);
        INSERT INTO todos VALUES(1,'s','旧任务',0),(2,'s','旧任务二',1);""")
    db.close()
    for _ in range(2):
        assert [r["status"] for r in Store(path).todos("s")] == ["pending", "completed"]
