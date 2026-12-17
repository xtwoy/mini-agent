import os
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.api.routes import routes
from app.llm.client import Live
from app.llm.demo import Demo
from app.runtime.agent import Agent
from app.storage.repository import Store


def create_app(agent=None):
    if agent is None:
        load_dotenv()
        mode = os.getenv("AGENT_MODE", "demo")
        if mode not in ("live", "demo"):
            raise ValueError("AGENT_MODE must be live or demo")
        model = (
            Demo()
            if mode == "demo"
            else Live(
                os.getenv("LLM_BASE_URL", "https://api.openai.com/v1"),
                os.getenv("LLM_MODEL", "gpt-4.1-mini"),
                os.getenv("LLM_API_KEY"),
            )
        )
        agent = Agent(Store(os.getenv("AGENT_DB", "agent.db")), model)
    api = FastAPI(title="MiniAgent")
    api.include_router(routes(agent))
    api.mount(
        "/", StaticFiles(directory=Path(__file__).resolve().parent.parent / "static", html=True)
    )
    return api
