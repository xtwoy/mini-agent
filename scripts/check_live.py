"""Explicit opt-in smoke test against the configured provider. Uses temporary business data."""

import asyncio
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from dotenv import load_dotenv

from app.common.primitives import uid
from app.llm.client import Live
from app.runtime.agent import Agent
from app.storage.repository import Store


async def main():
    load_dotenv()
    if os.getenv("AGENT_MODE") != "live" or not os.getenv("LLM_API_KEY"):
        raise SystemExit("未发送请求。请先配置 AGENT_MODE=live 与 LLM_API_KEY。")
    model = Live(
        os.getenv("LLM_BASE_URL", "https://api.openai.com/v1"),
        os.getenv("LLM_MODEL", "gpt-4.1-mini"),
        os.environ["LLM_API_KEY"],
    )
    with TemporaryDirectory() as root:
        agent = Agent(Store(Path(root) / "smoke.db"), model)
        sid = agent.store.create(uid(), "临时测试")
        for prompt, expected, term in [
            ("请调用计算器计算 37*19", "calculator", "703"),
            ("查询广州明天天气，如果有雨，请创建一条标题为带伞的待办。", "weather", "带伞"),
            ("查询我现在的待办，列出标题。", "todo", "带伞"),
        ]:
            run = await agent.chat(sid, uid(), prompt)
            names = [e["tool"] for e in run["trace"] if e["event"] == "attempt"]
            ok = run["state"] == "done" and expected in names and term in run["answer"]
            print(expected, run["state"], names, "PASS" if ok else "FAIL")
            if not ok:
                raise SystemExit(1)
        if [x["title"] for x in agent.store.todos(sid)] != ["带伞"]:
            raise SystemExit("待办写入校验未通过")


if __name__ == "__main__":
    asyncio.run(main())
