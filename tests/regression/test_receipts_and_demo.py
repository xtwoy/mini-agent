from app.common.primitives import uid
from app.llm.demo import call


async def test_invalid_count_cannot_report_success(agent, sid, script):
    script(call("todo", action="create", title="面试", count=10), {"content": "已添加10条待办"})
    r = await agent.chat(sid, uid(), "添加10条面试待办")
    assert r["state"] == "rejected" and "已添加" not in r["answer"]
    assert not agent.store.todos(sid)


async def test_valid_repair_after_invalid_count(agent, sid, script):
    script(
        call("todo", action="create", title="面试", count=0),
        call("todo", action="create", title="面试"),
        {"content": "已添加一条"},
    )
    r = await agent.chat(sid, uid(), "添加一条面试待办")
    assert r["state"] == "done" and len(agent.store.todos(sid)) == 1


async def test_late_confirmation_after_history_compaction(agent, sid):
    agent.budget = 3100
    await agent.chat(sid, uid(), "添加待办 面试")
    proposal = await agent.chat(sid, uid(), "删除 1")
    for _ in range(6):
        await agent.chat(sid, uid(), "讨论别的事情" * 64)
    assert (
        agent.store.rows("select covered from sessions where id=?", sid)[0]["covered"]
        > proposal["seq"]
    )
    await agent.confirm(sid, proposal["id"], True)
    r = await agent.chat(sid, uid(), "上次操作是什么")
    assert '"deleted"' in str(r["context"]["messages"])
    other = agent.store.create("another", "other")
    assert "deleted" not in str((await agent.chat(other, uid(), "你好"))["context"])
    assert r["context"]["input_tokens"] <= r["context"]["limit"]


async def test_demo_no_invented_forecast(agent, sid):
    r = await agent.chat(sid, uid(), "添加待办 查询广州天气")
    assert "有雨" not in r["answer"]
    assert [e["tool"] for e in r["trace"] if e["event"] == "call"] == ["todo"]


async def test_demo_unsupported_day(agent, sid):
    assert "今天小雨" not in (await agent.chat(sid, uid(), "广州后天天气"))["answer"]


async def test_empty_title_separator(agent, sid):
    await agent.chat(sid, uid(), "添加待办：")
    assert not agent.store.todos(sid)
