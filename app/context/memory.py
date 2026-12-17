import json
import re
from typing import Protocol


class MemoryPolicy(Protocol):
    def compress(self, memory: dict, summary: str, turn: dict) -> tuple[dict, str]: ...


class RollingMemory:
    def compress(self, memory, summary, turn):
        facts = memory.copy()
        remember(facts, turn)
        excerpt = summary + "\n问 " + turn["prompt"][:90] + " 答 " + turn["answer"][:90]
        return facts, excerpt[-500:]


def declared_name(text):
    m = re.fullmatch(r"我叫(?!什么|啥|谁)([一-龥a-zA-Z0-9_]{1,12})[。！]?", text)
    return m[1] if m else None


def remember(memory, turn):
    # Only explicit declarations and successful typed tool data. Never extract facts from assistant prose.
    if name := declared_name(turn["prompt"]):
        memory["name"] = name
    calls = {}
    for msg in json.loads(turn["messages"]):
        for c in msg.get("tool_calls", []):
            calls[c["id"]] = c["function"]["name"]

        if msg["role"] != "tool":
            continue
        tool = calls.get(msg["tool_call_id"])
        data = json.loads(msg["content"])
        if isinstance(data, dict):
            if tool == "weather" and "weather" in data and "city" in data:
                memory["last_city"] = data["city"]
            if tool == "calculator" and type(data.get("value")) in (int, float):
                memory["last_result"] = data["value"]
            if tool == "read_docs" and "document" in data:
                memory["reading"] = {"document": data["document"], "next_line": data["next_line"]}
            if tool == "todo" and "todos" in data:
                memory["page"] = {
                    "next_after": data.get("next_after"),
                    "filter": data.get("filter"),
                }
