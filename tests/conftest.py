import pytest

from app.llm.demo import Demo
from app.runtime.agent import Agent
from app.storage.repository import Store


@pytest.fixture
def agent(tmp_path):
    return Agent(Store(tmp_path / "test.db"), Demo())


@pytest.fixture
def sid(agent):
    return agent.store.create("alice", "one")


class Script:
    mode = "script"

    def __init__(self, *messages):
        self.responses = iter(messages)
        self.seen = []

    async def reply(self, messages, tools):
        self.seen.append((messages, tools))
        response = next(self.responses)
        if isinstance(response, Exception):
            raise response
        return response


@pytest.fixture
def script(agent):
    def use(*messages):
        agent.model = Script(*messages)
        return agent.model

    return use
