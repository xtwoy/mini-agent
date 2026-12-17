"""Read only known, versioned Markdown documents. Model inputs cannot specify paths."""

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

ROOT = Path(__file__).resolve().parents[2]
FILES = {
    "guide": ROOT / "README.md",
    "retry": ROOT / "docs/design-question-04.md",
    "tests": ROOT / "docs/verification.md",
}


class ReadDocs(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    document: Literal["guide", "retry", "tests"]
    start: int = Field(
        default=1, ge=1, le=100000, description="起始行，从 1 开始。继续时使用 next_line"
    )


def read_docs(_, args):
    path = FILES[args["document"]]
    lines = path.read_text(encoding="utf8").splitlines()
    start = args["start"]
    if start > len(lines):
        return {"error": "起始行超过文档范围", "lines": len(lines)}
    end = start - 1
    chunk = []
    for line in lines[start - 1 : start + 13]:
        if len("\n".join([*chunk, line]).encode()) > 2200:
            break
        chunk.append(line)
        end += 1
    if not chunk:
        return {"error": "文档单行过长，请拆分源文档"}
    return {
        "document": args["document"],
        "start": start,
        "end": end,
        "next_line": end + 1 if end < len(lines) else None,
        "text": "\n".join(chunk),
    }
