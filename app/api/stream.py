"""Stream observable runtime events. Disconnection never restarts a write."""

import asyncio

from fastapi.responses import StreamingResponse

from app.common.primitives import Conflict, dump


def stream_run(agent, sid, body, active):
    events = asyncio.Queue()

    async def run():
        try:
            result = await agent.chat(sid, body.request_id, body.prompt, on_event=events.put_nowait)
            events.put_nowait(
                {
                    "event": "final",
                    "id": result["id"],
                    "state": result["state"],
                    "answer": result["answer"],
                }
            )
        except Conflict as exc:
            events.put_nowait({"event": "error", "detail": str(exc)})
        except Exception:
            events.put_nowait({"event": "error", "detail": "运行中断，请核实原请求。"})
        finally:
            events.put_nowait(None)

    async def frames():
        task = asyncio.create_task(run())
        active.add(task)
        task.add_done_callback(active.discard)
        while True:
            try:
                item = await asyncio.wait_for(events.get(), 10)
            except TimeoutError:
                yield ": keep-alive\n\n"
                continue
            if item is None:
                break
            yield "data: " + dump(item) + "\n\n"

    return StreamingResponse(
        frames(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )
