import asyncio
import json

import httpx
import pytest

from app.common.primitives import dump, uid
from app.context.tokens import encoder
from app.llm.demo import call
from app.main import create_app
from app.tools.documents import FILES, read_docs


async def test_token_accounting(agent, sid):
    r = await agent.chat(sid, uid(), "hello 世界 <|endoftext|> 🍎")
    c = r["context"]
    payload = dump({"messages": c["messages"], "tools": agent.tools.specs()})
    assert c["input_tokens"] == len(encoder().encode_ordinary(payload))
    assert c["input_tokens"] + c["reserve"] <= c["window"]
    assert c["covered"] == 0


async def test_budget_no_side_effect(agent, sid):
    await agent.chat(sid, uid(), "我叫阿青")
    agent.budget = 1100
    r = await agent.chat(sid, uid(), "创建待办 买菜")
    assert r["state"] == "error" and not agent.store.todos(sid)
    assert agent.store.rows("SELECT covered FROM sessions WHERE id=?", sid)[0]["covered"] == 0


async def test_replace_memory(agent, sid):
    class Drop:
        def compress(self, memory, summary, turn):
            return {}, "已清除旧轮次"

    agent.memory = Drop()
    agent.budget = 3200
    for _ in range(9):
        r = await agent.chat(sid, uid(), "普通对话" * 100)
    assert r["context"]["summary"] == "已清除旧轮次"


@pytest.mark.parametrize("key", FILES)
def test_documents_no_gaps(key):
    start = 1
    lines = []
    while start:
        page = read_docs(None, {"document": key, "start": start})
        assert page["start"] == start
        assert len(dump(page).encode()) <= 3000
        lines.extend(page["text"].split("\n"))
        assert len(lines) == page["end"]
        start = page["next_line"]
    assert lines == FILES[key].read_text(encoding="utf8").splitlines()


async def test_docs_followup(agent, sid):
    first = await agent.chat(sid, uid(), "阅读幂等设计")
    second = await agent.chat(sid, uid(), "继续阅读")
    a, b = [json.loads(r["messages"][2]["content"]) for r in (first, second)]
    assert a["next_line"] == b["start"] and a["document"] == b["document"] == "retry"


@pytest.mark.parametrize("key", [".env", "../README.md", "/etc/passwd", "guide.md"])
async def test_reject_unknown_docs(agent, sid, script, key):
    script(call("read_docs", document=key), {"content": "done"})
    r = await agent.chat(sid, uid(), "read")
    assert "参数无效" in r["messages"][2]["content"]
    assert not any(e["event"] == "attempt" for e in r["trace"])


async def test_sse_replay_and_ownership(agent):
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app(agent)), base_url="http://test"
    ) as client:
        client.headers["Authorization"] = "Bearer " + uid()
        sid = (await client.post("/api/sessions", json={})).json()["id"]
        path = f"/api/sessions/{sid}/stream"

        async def send(prompt):
            r = await client.post(path, json={"request_id": "r", "prompt": prompt})
            assert r.headers["content-type"].startswith("text/event-stream")
            return [
                json.loads(line[6:]) for line in r.text.splitlines() if line.startswith("data: ")
            ]

        first = await send("添加待办 开会")
        assert first[0]["event"] == "context" and first[-1]["event"] == "final"
        assert any(e["event"] == "result" for e in first)
        assert await send("添加待办 开会") == [first[-1]]
        assert (await send("修改内容"))[-1]["event"] == "error"
        assert len(agent.store.todos(sid)) == 1
        client.headers["Authorization"] = "Bearer " + uid()
        assert (await client.post(path, json={"request_id": "r", "prompt": "x"})).status_code == 404


async def test_disconnect(agent, sid):
    from app.api.schemas import Chat
    from app.api.stream import stream_run

    tasks = set()
    stream = stream_run(agent, sid, Chat(prompt="添加待办 开会", request_id="same"), tasks)
    assert "context" in await anext(stream.body_iterator)
    await stream.body_iterator.aclose()
    await asyncio.gather(*tasks)
    r = await agent.chat(sid, "same", "添加待办 开会")
    assert r["state"] == "done" and len(agent.store.todos(sid)) == 1


async def test_doc_cursor_after_compression(agent, sid):
    agent.budget = 3400
    first = await agent.chat(sid, uid(), "阅读幂等设计")
    start = json.loads(first["messages"][2]["content"])["next_line"]
    for _ in range(9):
        await agent.chat(sid, uid(), "普通对话" * 80)
    nxt = await agent.chat(sid, uid(), "继续阅读")
    assert nxt["context"]["memory"]["reading"]["next_line"] == start
    assert json.loads(nxt["messages"][2]["content"])["start"] == start


async def test_document_does_not_override_city(agent, sid):
    await agent.chat(sid, uid(), "厦门天气")
    await agent.chat(sid, uid(), "阅读幂等设计")
    assert "厦门" in (await agent.chat(sid, uid(), "明天呢"))["answer"]


async def test_pagination_after_compression(agent, sid):
    agent.budget = 3400
    for i in range(6):
        await agent.chat(sid, uid(), f"添加待办 写周报{i}")
    await agent.chat(sid, uid(), "查看待办")
    for _ in range(9):
        await agent.chat(sid, uid(), "普通对话" * 80)
    page = await agent.chat(sid, uid(), "下一页")
    assert page["context"]["memory"]["page"]["next_after"] == 5
    assert "#6" in page["answer"]
