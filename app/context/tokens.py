"""Count the serialized input locally, separately from provider-reported usage."""

import hashlib
import os
from functools import lru_cache
from pathlib import Path

import tiktoken

from app.common.primitives import dump

OUTPUT_RESERVE = 1024


@lru_cache(maxsize=1)
def encoder():
    folder = Path(__file__).parent / "encodings"
    vocab = folder / "fb374d419588a4632f3f557e76b4b70aebbca790"
    if (
        hashlib.sha256(vocab.read_bytes()).hexdigest()
        != "446a9538cb6c348e3516120d7c08b09f57c36495e2acfffe59a5bf8b0cfb1a2d"
    ):
        raise RuntimeError("本地词表校验失败")
    old = os.environ.get("TIKTOKEN_CACHE_DIR")
    try:
        os.environ["TIKTOKEN_CACHE_DIR"] = str(folder)
        return tiktoken.get_encoding("o200k_base")
    finally:
        if old is None:
            os.environ.pop("TIKTOKEN_CACHE_DIR", None)
        else:
            os.environ["TIKTOKEN_CACHE_DIR"] = old


def count_input(specs, messages):
    return len(encoder().encode_ordinary(dump({"messages": messages, "tools": specs})))
