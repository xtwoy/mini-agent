from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum

from pydantic import BaseModel, ConfigDict


class Policy(StrEnum):
    READ = "read_only"
    SET = "idempotent"
    KEY = "keyed"
    UNSAFE = "non_idempotent"


class Args(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)


@dataclass
class Tool:
    name: str
    description: str
    schema: type[BaseModel]
    policy: Policy | Callable[[dict], Policy]
    fn: Callable
    timeout: float = 5
    retries: int = 2
    prepare: Callable | None = None


class Registry(dict):
    def register(self, name, description, schema, policy, fn, *, prepare=None):
        if name in self:
            raise ValueError(name)
        self[name] = Tool(name, description, schema, policy, fn, prepare=prepare)

    def specs(self):
        return [
            {
                "type": "function",
                "function": {
                    "name": t.name,
                    "description": t.description,
                    "parameters": t.schema.model_json_schema(),
                },
            }
            for t in self.values()
        ]
