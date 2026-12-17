import asyncio
import time

import pytest

from app.common.primitives import uid
from app.llm.demo import call


@pytest.mark.parametrize(
    "text",
    [
        "不要添加待办 写周报",
        "广州天气，下雨也不要提醒我带伞",
        "如何添加待办 写周报？",
        "广州天气，如果不下雨才提醒我带伞",
    ],
)
async def test_demo_no_accidental_write(agent, sid, text):
    await agent.chat(sid, uid(), text)
    assert not agent.store.todos(sid)


async def test_name_after_repeat_and_compression(agent, sid):
    agent.budget = 3200
    await agent.chat(sid, uid(), "我叫小林")
    for _ in range(2):
        assert "小林" in (await agent.chat(sid, uid(), "我叫什么"))["answer"]
    for i in range(20):
        await agent.chat(sid, uid(), "测试" * 50 + str(i))
    assert "小林" in (await agent.chat(sid, uid(), "我叫什么"))["answer"]
    await agent.chat(sid, uid(), "我叫小李")
    assert "小李" in (await agent.chat(sid, uid(), "我叫什么"))["answer"]


async def test_display_number_and_title(agent, sid):
    await agent.chat(sid, uid(), "添加一条待办 查询广州天气")
    assert len(agent.store.todos(sid)) == 1
    assert "已完成" in (await agent.chat(sid, uid(), "完成 #1"))["answer"]


async def test_large_todo_list(agent, sid):
    for i in range(12):
        await agent.chat(sid, uid(), "添加待办 " + str(i) + "事" * 100)
    r = await agent.chat(sid, uid(), "查看待办")
    assert "#1 " in r["answer"] and "下一页" in r["answer"]
    r = await agent.chat(sid, uid(), "下一页")
    assert "#6 " in r["answer"] and "#1 " not in r["answer"]
    r = await agent.chat(sid, uid(), "下一页")
    assert "#12 " in r["answer"] and "下一页" not in r["answer"]


async def test_timeout_during_write(agent, sid):
    agent.timeout = 0.05
    t = agent.tools["todo"]
    create = t.fn

    def slow(e, a):
        time.sleep(0.1)
        return create(e, a)

    t.fn = slow
    r = await agent.chat(sid, "req", "添加待办 开会")
    assert r["state"] == "unknown"
    await asyncio.sleep(0.14)
    replay = await agent.chat(sid, "req", "添加待办 开会")
    assert "已提交" in replay["answer"]
    assert len(agent.store.todos(sid)) == 1


async def test_model_cannot_claim_success_on_rejected_mutation(agent, sid, script):
    script(
        call("todo", action="create", title="A"),
        call("todo", action="create", title="B"),
        {"content": "两项均已创建"},
    )
    r = await agent.chat(sid, uid(), "创建A和B")
    assert "两项均已创建" not in r["answer"]
    assert len(agent.store.todos(sid)) == 1


async def test_filtered_pages_keep_filter(agent, sid):
    for i in range(7):
        await agent.chat(sid, uid(), f"添加待办 任务{i}")
    await agent.chat(sid, uid(), "取消 6")
    await agent.chat(sid, uid(), "查看待处理待办")
    r = await agent.chat(sid, uid(), "下一页")
    assert "#7 " in r["answer"] and "#6 " not in r["answer"]


async def test_typed_memory_does_not_cross_sessions(agent, sid):
    other = agent.store.create("alice", "two")
    agent.budget = 3200
    await agent.chat(sid, uid(), "我叫小敏")
    await agent.chat(sid, uid(), "计算 3*7")
    await agent.chat(sid, uid(), "厦门天气")
    for _ in range(12):
        await agent.chat(sid, uid(), "对话" * 50)
    r = await agent.chat(sid, uid(), "我叫什么")
    assert r["context"]["memory"] == {"name": "小敏", "last_result": 21, "last_city": "厦门"}
    assert "小敏" not in (await agent.chat(other, uid(), "我叫什么"))["answer"]
    assert "42" in (await agent.chat(sid, uid(), "再乘 2"))["answer"]


async def test_rejected_truncated_model_response(monkeypatch, agent, sid):
    import httpx

    from app.llm.client import Live

    async def post(self, url, headers, json):
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json={
                "choices": [
                    {
                        "finish_reason": "length",
                        "message": call("todo", action="create", title="部分输出"),
                    }
                ]
            },
        )

    monkeypatch.setattr(httpx.AsyncClient, "post", post)
    agent.model = Live("https://example.invalid/v1", "mock", uid())
    r = await agent.chat(sid, uid(), "test")
    assert r["state"] == "error" and not agent.store.todos(sid)
