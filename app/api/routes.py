import hashlib

from fastapi import APIRouter, Depends, Header, HTTPException

from app.api.schemas import Chat, Decision, Session
from app.api.stream import stream_run
from app.common.primitives import Conflict


def owner(authorization: str = Header(default="")):
    if not authorization.startswith("Bearer ") or len(authorization) < 39:
        raise HTTPException(401, "需要本地身份令牌")
    return hashlib.sha256(authorization.encode()).hexdigest()


def routes(agent):
    api = APIRouter(prefix="/api/sessions")
    db = agent.store

    def owned(sid: str, user: str = Depends(owner)):
        if not db.owns(sid, user):
            raise HTTPException(404, "会话不存在")
        return sid

    @api.get("")
    def sessions(user: str = Depends(owner)):
        return {
            "mode": agent.model.mode,
            "sessions": db.sessions(user),
        }

    @api.post("")
    def create(body: Session, user: str = Depends(owner)):
        return {"id": db.create(user, body.title)}

    @api.get("/{sid}")
    def history(sid: str = Depends(owned)):
        return {"runs": db.history(sid), "todos": db.todos(sid)}

    @api.get("/{sid}/runs/{run}")
    def details(run: str, sid: str = Depends(owned)):
        result = db.run_details(sid, run)
        if result is None:
            raise HTTPException(404)
        return result

    @api.post("/{sid}/chat")
    async def chat(body: Chat, sid: str = Depends(owned)):
        try:
            return await agent.chat(sid, body.request_id, body.prompt)
        except Conflict as e:
            raise HTTPException(409, str(e)) from e

    @api.post("/{sid}/runs/{run}/decision")
    async def confirm(run: str, body: Decision, sid: str = Depends(owned)):
        try:
            return await agent.confirm(sid, run, body.approve)
        except LookupError as exc:
            raise HTTPException(404, "确认请求不存在") from exc
        except Conflict as exc:
            raise HTTPException(409, str(exc)) from exc

    active = set()

    @api.post("/{sid}/stream")
    async def stream(body: Chat, sid: str = Depends(owned)):
        return stream_run(agent, sid, body, active)

    return api
