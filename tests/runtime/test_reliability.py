import asyncio
import time

import pytest

from app.common.primitives import Conflict
from app.llm.demo import call
from app.tools.registry import Policy
from app.tools.todo import mutate


def events(run, event):
    return [e for e in run["trace"] if e["event"] == event]


async def test_response_lost_after_commit(agent, sid):
    t = agent.tools["todo"]
    create = t.fn

    def lost(e, args):
        create(e, args)
        raise TimeoutError

    t.fn = lost
    r = await agent.chat(sid, "one", "添加待办 开会")
    assert len(events(r, "recovered")) == len(events(r, "attempt")) == 1
    assert len(agent.store.todos(sid)) == 1 and "开会" in r["answer"]


async def test_failure_before_commit(agent, sid):
    t = agent.tools["todo"]
    create = t.fn

    def fail(e, a):
        t.fn = create
        raise ConnectionError

    t.fn = fail
    r = await agent.chat(sid, "one", "添加待办 开会")
    x, y = events(r, "attempt")
    assert x["attempt"] != y["attempt"] and x["operation"] == y["operation"]
    assert len(agent.store.todos(sid)) == 1


async def test_concurrent_database_writes(agent, sid):
    db = agent.store
    db.execute("INSERT INTO runs(id,sid) VALUES('r',?)", sid)

    def write(title="会议"):
        return db.write(
            sid, "r", "op", "todo", {"action": "create", "title": title, "count": 1}, mutate
        )

    results = await asyncio.gather(*(asyncio.to_thread(write) for _ in range(12)))
    assert all(r == results[0] for r in results)
    assert len(db.todos(sid)) == 1
    with pytest.raises(Conflict):
        write("修改标题")


async def test_transaction_rolls_back(agent, sid):
    db = agent.store
    db.execute("INSERT INTO runs(id,sid) VALUES('r',?)", sid)
    db.execute(
        "CREATE TRIGGER fail BEFORE UPDATE ON operations BEGIN SELECT RAISE(ABORT,'fail'); END"
    )
    import sqlite3

    with pytest.raises(sqlite3.IntegrityError):
        db.write(sid, "r", "op", "todo", {"action": "create", "title": "a", "count": 1}, mutate)
    assert not db.todos(sid) and not db.receipt("r")


async def test_explicit_duplicates(agent, sid):
    await agent.chat(sid, "one", "创建两条待办 测试")
    assert len(agent.store.todos(sid)) == 2
    await agent.chat(sid, "two", "添加待办 测试")
    assert len(agent.store.todos(sid)) == 3


@pytest.mark.parametrize("title", ["开会", "参加会议"])
async def test_replan(agent, sid, script, title):
    script(
        call("todo", action="create", title="开会"),
        call("todo", action="create", title=title),
        {"content": "结束"},
    )
    r = await agent.chat(sid, "one", "开会")
    assert len(agent.store.todos(sid)) == 1
    assert len(events(r, "attempt")) == 1
    if title == "开会":
        assert events(r, "replay")
    else:
        assert "error" in events(r, "result")[-1]["result"]


async def test_unsafe_timeout(agent, sid, script):
    def fail(e, a):
        raise TimeoutError

    t = agent.tools["todo"]
    t.fn, t.policy = fail, Policy.UNSAFE
    script(call("todo", action="create", title="开会"))
    r = await agent.chat(sid, "one", "开会")
    assert r["state"] == "unknown" and len(events(r, "attempt")) == 1


async def test_late_thread(agent, sid):
    t = agent.tools["todo"]
    create = t.fn

    def slow(e, a):
        time.sleep(0.03)
        return create(e, a)

    t.fn, t.timeout = slow, 0.005
    r = await agent.chat(sid, "one", "添加待办 开会")
    await asyncio.sleep(0.08)
    assert len(agent.store.todos(sid)) == 1
    assert events(r, "uncertain")


async def test_request_replay(agent, sid):
    async def send():
        return await agent.chat(sid, "one", "添加待办 开会")

    r1, r2 = await asyncio.gather(send(), send())
    assert r1 == r2 and len(agent.store.todos(sid)) == 1
    with pytest.raises(Conflict):
        await agent.chat(sid, "one", "修改内容")


async def test_restart(agent, sid):
    from app.runtime.agent import Agent
    from app.storage.repository import Store

    r = await agent.chat(sid, "one", "添加待办 开会")
    db = Store(agent.store.path)
    other = Agent(db, agent.model)
    assert await other.chat(sid, "one", "添加待办 开会") == r
    db.execute("UPDATE runs SET state='running' WHERE id=?", r["id"])
    recovered = await other.chat(sid, "one", "添加待办 开会")
    assert "已提交" in recovered["answer"] and len(db.todos(sid)) == 1
