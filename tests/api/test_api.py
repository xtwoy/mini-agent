import httpx
import pytest

from app.common.primitives import uid
from app.llm.client import Live
from app.main import create_app


async def test_user_scope(agent):
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app(agent)), base_url="http://test"
    ) as c:
        assert (await c.get("/api/sessions")).status_code == 401
        c.headers["Authorization"] = "Bearer " + uid()
        path = "/api/sessions/" + (await c.post("/api/sessions", json={})).json()["id"]
        payload = {"prompt": "广州天气", "request_id": "req"}
        run = (await c.post(path + "/chat", json=payload)).json()
        assert (await c.get(path)).json()["runs"][0]["answer"] == run["answer"]
        details = path + "/runs/" + run["id"]
        assert (await c.get(details)).json() == run
        assert (await c.post(path + "/chat", json=dict(payload, prompt="新"))).status_code == 409
        c.headers["Authorization"] = "Bearer " + uid()
        assert not (await c.get("/api/sessions")).json()["sessions"]
        assert (await c.get(path)).status_code == (await c.get(details)).status_code == 404
        assert (await c.post(path + "/chat", json=payload)).status_code == 404


async def test_http_protocol(monkeypatch, agent, sid):
    from app.llm.demo import call

    seen = []

    async def post(self, url, headers, json):
        assert url == "https://example.invalid/v1/chat/completions"
        assert json["tools"][0]["function"]["parameters"]["type"] == "object"
        seen.append(json["messages"])
        if len(seen) == 1:
            m = call("calculator", expression="6*7")
        else:
            assert "42" in json["messages"][-1]["content"]
            m = {"content": "42"}
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json={
                "choices": [{"message": m}],
                "usage": {
                    "prompt_tokens": 50,
                    "completion_tokens": 9,
                    "total_tokens": 59,
                    "private": "omit",
                },
            },
        )

    monkeypatch.setattr(httpx.AsyncClient, "post", post)
    agent.model = Live("https://example.invalid/v1", "mock", uid())
    result = await agent.chat(sid, uid(), "六乘七")
    assert result["answer"] == "42"
    assert [e["total_tokens"] for e in result["trace"] if e["event"] == "usage"] == [59, 59]
    assert "omit" not in str(result)


def test_missing_key():
    with pytest.raises(ValueError):
        Live("x", "y", "")


async def test_boot(monkeypatch, tmp_path):
    monkeypatch.setenv("AGENT_MODE", "demo")
    monkeypatch.setenv("AGENT_DB", str(tmp_path / "demo.db"))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app()), base_url="http://test"
    ) as c:
        assert "MiniAgent" in (await c.get("/")).text
        assert (
            await c.get("/api/sessions/unknown", headers={"Authorization": "Bearer " + uid()})
        ).status_code == 404


@pytest.mark.parametrize("code,tries", [(401, 1), (429, 3)])
async def test_http_failure(agent, sid, code, tries):
    seen = []

    async def fail(messages, tools):
        seen.append(1)
        httpx.Response(
            code, request=httpx.Request("POST", "https://example.invalid")
        ).raise_for_status()

    agent.model.reply = fail
    r = await agent.chat(sid, uid(), "hello")
    assert len(seen) == tries and r["state"] == "error"


async def test_check_live(monkeypatch):
    from app.llm.demo import call
    from scripts.check_live import main

    monkeypatch.setenv("AGENT_MODE", "demo")
    with pytest.raises(SystemExit):
        await main()
    monkeypatch.setenv("AGENT_MODE", "live")
    monkeypatch.setenv("LLM_API_KEY", uid())
    replies = iter(
        [
            call("calculator", expression="37*19"),
            {"content": "703"},
            call("weather", city="广州"),
            call("todo", action="create", title="带伞"),
            {"content": "已创建带伞"},
            call("todo", action="list"),
            {"content": "带伞"},
        ]
    )

    async def reply(self, messages, tools):
        return next(replies)

    monkeypatch.setattr(Live, "reply", reply)
    await main()
