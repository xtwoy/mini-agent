import asyncio
import threading

import pytest

from app.common.primitives import Conflict, uid
from app.llm.demo import call
from app.tools.registry import Args, Policy


async def test_late_operation_cannot_reverse_completion(agent, sid):
    await agent.chat(sid, uid(), "添加待办 面试")
    tool = agent.tools["todo"]
    original = tool.fn
    release = threading.Event()
    finished = threading.Event()

    def hold(e, a):
        if a.get("status") != "in_progress":
            return original(e, a)
        release.wait(3)
        try:
            return original(e, a)
        finally:
            finished.set()

    tool.fn = hold
    agent.timeout = 0.15
    assert (await agent.chat(sid, "slow", "开始 1"))["state"] == "unknown"
    agent.timeout = 5
    await agent.chat(sid, "new", "完成 1")
    release.set()
    assert await asyncio.to_thread(finished.wait, 2)
    assert agent.store.todos(sid)[0]["status"] == "completed"
    assert (await agent.chat(sid, "slow", "开始 1"))["state"] == "conflict"


async def test_unsafe_duplicate_success(agent, sid, script):
    sent = []
    agent.tools.register(
        "send", "fake", Args, Policy.UNSAFE, lambda *_: sent.append(True) or {"ok": True}
    )
    script(call("send"), call("send"), {"content": "ok"})
    result = await agent.chat(sid, uid(), "send once")
    assert sent == [True]
    assert agent.store.receipt(result["id"])["tool"] == "send"


async def test_wrong_model_delete(agent, sid, script):
    await agent.chat(sid, uid(), "添加待办 面试")
    script(call("todo", action="delete", id=1), {"content": "已删除"})
    result = await agent.chat(sid, uid(), "查看待办")
    assert agent.store.todos(sid)
    assert result["state"] == "pending"
    assert (await agent.confirm(sid, result["id"], False))["state"] == "cancelled"
    assert agent.store.todos(sid)


async def test_question_is_read_only(agent, sid):
    await agent.chat(sid, uid(), "添加待办需要哪些参数？")
    assert not agent.store.todos(sid)


async def test_unsupported_city(agent, sid):
    await agent.chat(sid, uid(), "广州天气")
    assert "广州今天小雨" not in (await agent.chat(sid, uid(), "杭州天气"))["answer"]


async def test_confirm_replay_after_restart(agent, sid):
    from app.runtime.agent import Agent
    from app.storage.repository import Store

    await agent.chat(sid, uid(), "添加待办 面试")
    r = await agent.chat(sid, uid(), "删除 1")
    assert "面试" in r["answer"]
    other = Agent(Store(agent.store.path), agent.model)
    a, b = await asyncio.gather(*(other.confirm(sid, r["id"], True) for _ in range(2)))
    assert a == b and a["state"] == "confirmed" and not agent.store.todos(sid)
    assert len(agent.store.rows("SELECT id FROM operations WHERE run=?", r["id"])) == 1
    with pytest.raises(Conflict):
        await other.confirm(sid, r["id"], False)


async def test_stale_confirmation(agent, sid):
    await agent.chat(sid, uid(), "添加待办 面试")
    r = await agent.chat(sid, uid(), "删除 1")
    await agent.chat(sid, uid(), "完成 1")
    assert (await agent.confirm(sid, r["id"], True))["state"] == "conflict"
    assert agent.store.todos(sid)[0]["status"] == "completed"


async def test_decision_endpoint(agent):
    import httpx

    from app.main import create_app

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app(agent)), base_url="http://test"
    ) as c:
        header = "Bearer " + uid()
        c.headers["Authorization"] = header
        sid = (await c.post("/api/sessions", json={})).json()["id"]
        await agent.chat(sid, uid(), "添加待办 面试")
        r = await agent.chat(sid, uid(), "删除 1")
        url = f"/api/sessions/{sid}/runs/{r['id']}/decision"
        c.headers["Authorization"] = "Bearer " + uid()
        assert (await c.post(url, json={"approve": True})).status_code == 404
        c.headers["Authorization"] = header
        assert (await c.post(url, json={"approve": "yes"})).status_code == 422
        assert (await c.post(url, json={"approve": True, "id": 2})).status_code == 422
        assert (await c.post(url, json={"approve": False})).json()["state"] == "cancelled"
        assert (await c.post(url, json={"approve": True})).status_code == 409
        assert agent.store.todos(sid)


async def test_unsafe_value_error_after_side_effect(agent, sid, script):
    hits = []

    def fail(*args):
        hits.append(1)
        raise ValueError("lost result")

    agent.tools.register("send", "fake", Args, Policy.UNSAFE, fail)
    script(call("send"), call("send"))
    r = await agent.chat(sid, uid(), "send")
    assert r["state"] == "unknown" and len(hits) == 1


async def test_db_wait_does_not_block_event_loop(agent, sid):
    original = agent.store.get_run
    release = threading.Event()

    def slow(*args):
        assert release.wait(2)
        return original(*args)

    agent.store.get_run = slow
    task = asyncio.create_task(agent.chat(sid, uid(), "你好"))
    await asyncio.sleep(0.03)
    release.set()
    assert (await task)["state"] == "done"


async def test_receipt_visible_after_failed_answer(agent, sid, script):
    script(call("todo", action="create", title="面试任务"), None, None, None)
    failed = await agent.chat(sid, uid(), "安排一次面试")
    assert failed["state"] == "error"
    model = script({"content": "有回执"})
    await agent.chat(sid, uid(), "刚才成功了吗")
    msgs = model.seen[0][0]
    assert "面试任务" in msgs[-2]["content"]
    assert [m["role"] for m in msgs] == ["system", "user", "assistant", "user"]


async def test_reject_version_supplied_by_model(agent, sid, script):
    await agent.chat(sid, uid(), "添加待办 面试")
    script(
        call("todo", action="set_status", status="completed", id=1, expected_version=0),
        {"content": "未修改"},
    )
    r = await agent.chat(sid, uid(), "完成 1")
    assert not r["planned_op"] and agent.store.todos(sid)[0]["status"] == "pending"
