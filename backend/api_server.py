import asyncio
import json
import threading
import time
import uuid
from typing import Optional, List

from fastapi import FastAPI, HTTPException, Header
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
import uvicorn

app = FastAPI(title="Nexus Local API", version="1.0.0")

_model_manager = None
_settings_manager = None


def init(model_manager, settings_manager):
    global _model_manager, _settings_manager
    _model_manager = model_manager
    _settings_manager = settings_manager


class ChatMessage(BaseModel):
    role: str
    content: str


class ChatRequest(BaseModel):
    model: str = "nexus-local"
    messages: List[ChatMessage]
    stream: bool = False
    max_tokens: Optional[int] = None
    temperature: Optional[float] = None
    top_p: Optional[float] = None


def _check_auth(authorization: Optional[str]):
    if _settings_manager is None:
        return
    api_key = _settings_manager.get("api_server.api_key", "")
    if not api_key:
        return
    if authorization is None or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing API key")
    if authorization[7:] != api_key:
        raise HTTPException(status_code=403, detail="Invalid API key")


@app.get("/v1/models")
def list_models(authorization: Optional[str] = Header(None)):
    _check_auth(authorization)
    name = "nexus-local"
    if _model_manager and _model_manager.is_loaded():
        name = _model_manager.model_name() or "nexus-local"
    return {
        "object": "list",
        "data": [{"id": name, "object": "model", "created": int(time.time()), "owned_by": "nexus"}],
    }


_MAX_MESSAGE_BYTES = 100_000  # 100 KB per message

@app.post("/v1/chat/completions")
async def chat_completions(req: ChatRequest, authorization: Optional[str] = Header(None)):
    _check_auth(authorization)
    if _model_manager is None or not _model_manager.is_loaded():
        raise HTTPException(status_code=503, detail="No model loaded")
    for m in req.messages:
        if len(m.content.encode()) > _MAX_MESSAGE_BYTES:
            raise HTTPException(
                status_code=400,
                detail=f"Message too large (max {_MAX_MESSAGE_BYTES // 1000} KB)"
            )

    messages = [{"role": m.role, "content": m.content} for m in req.messages]
    settings = _settings_manager.all() if _settings_manager else {}
    gen = {
        "max_tokens": req.max_tokens or settings.get("model", {}).get("max_tokens", 2048),
        "temperature": req.temperature if req.temperature is not None else settings.get("model", {}).get("temperature", 0.7),
        "top_p": req.top_p if req.top_p is not None else settings.get("model", {}).get("top_p", 0.9),
        "top_k": settings.get("model", {}).get("top_k", 40),
        "repeat_penalty": settings.get("model", {}).get("repeat_penalty", 1.1),
    }
    comp_id = f"chatcmpl-{uuid.uuid4().hex[:12]}"
    model_name = _model_manager.model_name() or "nexus-local"

    if req.stream:
        async def generate():
            loop = asyncio.get_event_loop()

            def _stream():
                for tok in _model_manager.stream(messages, gen):
                    yield tok

            for tok in _stream():
                chunk = {
                    "id": comp_id,
                    "object": "chat.completion.chunk",
                    "created": int(time.time()),
                    "model": model_name,
                    "choices": [{"index": 0, "delta": {"content": tok}, "finish_reason": None}],
                }
                yield f"data: {json.dumps(chunk)}\n\n"
            done = {
                "id": comp_id,
                "object": "chat.completion.chunk",
                "created": int(time.time()),
                "model": model_name,
                "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
            }
            yield f"data: {json.dumps(done)}\n\ndata: [DONE]\n\n"

        return StreamingResponse(generate(), media_type="text/event-stream")

    text = _model_manager.complete(messages, gen)
    return {
        "id": comp_id,
        "object": "chat.completion",
        "created": int(time.time()),
        "model": model_name,
        "choices": [{"index": 0, "message": {"role": "assistant", "content": text}, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
    }


@app.get("/health")
def health():
    loaded = _model_manager is not None and _model_manager.is_loaded()
    return {"status": "ok", "model_loaded": loaded}


_server = None


def stop_server():
    global _server
    if _server is not None:
        _server.should_exit = True
        _server = None


def run_in_thread(port: int = 1234):
    def _run():
        global _server
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        config = uvicorn.Config(app, host="127.0.0.1", port=port, loop="asyncio", log_level="warning")
        server = uvicorn.Server(config)
        _server = server
        loop.run_until_complete(server.serve())
    t = threading.Thread(target=_run, daemon=True)
    t.start()
    return t

    t = threading.Thread(target=_run, daemon=True)
    t.start()
    return t
