import json
from uuid import uuid4


def uid():
    return uuid4().hex


def dump(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


class Conflict(Exception):
    pass
