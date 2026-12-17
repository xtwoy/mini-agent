"""Normalize and validate model outputs."""


def parse(message):
    if not isinstance(message, dict):
        raise ValueError
    content = message.get("content")
    calls = message.get("tool_calls") or []
    if content is not None and not isinstance(content, str):
        raise ValueError
    if not isinstance(calls, list) or len(calls) > 6 or not (calls or (content or "").strip()):
        raise ValueError
    result = {"role": "assistant", "content": content}
    ids = set()
    for call in calls:
        try:
            key = call["id"]
            f = call["function"]
            name, raw = f["name"], f["arguments"]
            if (
                call["type"] != "function"
                or not all(isinstance(x, str) and x for x in (key, name, raw))
                or key in ids
                or len(key) > 128
                or len(name) > 80
                or len(raw) > (8192 if name == "todo" else 2048)
            ):
                raise ValueError
            ids.add(key)
            result.setdefault("tool_calls", []).append(
                {"id": key, "type": "function", "function": {"name": name, "arguments": raw}}
            )
        except (KeyError, TypeError) as exc:
            raise ValueError from exc
    # Only an explicitly public summary is eligible for trace. Never copy hidden reasoning.
    summary = message.get("decision_summary")
    return result, summary[:200] if isinstance(summary, str) else None
