"""Local web UI server — serves a browser-accessible chat interface on the LAN.

Access from any device on the same network: http://<host-ip>:7891
Streams tokens via Server-Sent Events. Talks to the existing ModelManager.
"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Generator

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, StreamingResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware
import uvicorn

_app = FastAPI(title="Nexus Web UI")
_app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

_model_manager = None
_settings_manager = None
_server_thread: threading.Thread | None = None

_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Nexus</title>
<style>
*{box-sizing:border-box;margin:0;padding:0}
body{font-family:system-ui,sans-serif;background:#0d0d0f;color:#f4f4f5;height:100dvh;display:flex;flex-direction:column}
header{padding:12px 20px;border-bottom:1px solid #27272a;display:flex;align-items:center;gap:10px}
header h1{font-size:18px;font-weight:700}
#model-label{font-size:12px;color:#71717a;margin-left:auto}
#chat{flex:1;overflow-y:auto;padding:20px;display:flex;flex-direction:column;gap:14px}
.msg{max-width:720px;line-height:1.6;padding:12px 16px;border-radius:10px;white-space:pre-wrap;word-break:break-word}
.user{background:#1e3a5f;align-self:flex-end}
.assistant{background:#18181b;border:1px solid #27272a;align-self:flex-start}
.thinking{color:#71717a;font-style:italic}
#bar{padding:12px 20px;border-top:1px solid #27272a;display:flex;gap:8px}
#input{flex:1;background:#18181b;border:1px solid #27272a;border-radius:8px;padding:10px 14px;color:#f4f4f5;font-size:15px;resize:none;min-height:44px;max-height:200px;outline:none}
#input:focus{border-color:#2563eb}
button{background:#2563eb;color:#fff;border:none;border-radius:8px;padding:0 20px;height:44px;cursor:pointer;font-size:14px;font-weight:600}
button:disabled{opacity:.4;cursor:default}
button.stop{background:#dc2626}
pre{background:#111;border-radius:6px;padding:12px;overflow-x:auto;margin-top:6px}
code{font-family:'Cascadia Code','Consolas',monospace;font-size:13px}
</style>
</head>
<body>
<header>
  <h1>Nexus</h1>
  <span id="model-label">Loading…</span>
</header>
<div id="chat"></div>
<div id="bar">
  <textarea id="input" placeholder="Message Nexus…" rows="1"></textarea>
  <button id="send-btn" onclick="send()">Send</button>
</div>
<script>
const chat=document.getElementById('chat'),input=document.getElementById('input'),btn=document.getElementById('send-btn');
let messages=[],es=null,aborted=false;

async function loadModel(){
  try{
    const r=await fetch('/v1/status');
    const d=await r.json();
    document.getElementById('model-label').textContent=d.model||'No model loaded';
  }catch{}
}
loadModel();

input.addEventListener('keydown',e=>{
  if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();send()}
});
input.addEventListener('input',()=>{
  input.style.height='auto';
  input.style.height=Math.min(input.scrollHeight,200)+'px';
});

function appendMsg(role,text){
  const d=document.createElement('div');
  d.className='msg '+role;
  d.dataset.role=role;
  d.textContent=text;
  chat.appendChild(d);
  chat.scrollTop=chat.scrollHeight;
  return d;
}

function send(){
  const text=input.value.trim();
  if(!text||es)return;
  input.value='';input.style.height='auto';
  messages.push({role:'user',content:text});
  appendMsg('user',text);
  const aEl=appendMsg('assistant','');
  btn.textContent='Stop';btn.onclick=stop;aborted=false;
  let buffer='';

  es=new EventSource('/stream?messages='+encodeURIComponent(JSON.stringify(messages)));
  es.onmessage=e=>{
    if(e.data==='[DONE]'){finish(aEl,buffer);return}
    try{
      const d=JSON.parse(e.data);
      const delta=d.choices?.[0]?.delta?.content||'';
      buffer+=delta;
      aEl.textContent=buffer;
      chat.scrollTop=chat.scrollHeight;
    }catch{}
  };
  es.onerror=()=>{if(!aborted)finish(aEl,buffer)};
}

function stop(){
  aborted=true;
  if(es){es.close();es=null;}
  btn.textContent='Send';btn.onclick=send;
}

function finish(el,text){
  if(es){es.close();es=null;}
  messages.push({role:'assistant',content:text});
  btn.textContent='Send';btn.onclick=send;
}
</script>
</body>
</html>"""


def init(model_manager, settings_manager):
    global _model_manager, _settings_manager
    _model_manager = model_manager
    _settings_manager = settings_manager


@_app.get("/", response_class=HTMLResponse)
async def index():
    return _HTML


@_app.get("/v1/status")
async def status():
    mm = _model_manager
    if mm and mm.is_loaded():
        return {"model": mm.model_name(), "loaded": True}
    return {"model": None, "loaded": False}


@_app.get("/stream")
async def stream(messages: str):
    try:
        msgs = json.loads(messages)
    except Exception:
        return JSONResponse({"error": "Invalid messages"}, status_code=400)

    mm = _model_manager
    if mm is None or not mm.is_loaded():
        def _no_model() -> Generator:
            yield "data: " + json.dumps({"choices": [{"delta": {"content": "No model loaded."}}]}) + "\n\n"
            yield "data: [DONE]\n\n"
        return StreamingResponse(_no_model(), media_type="text/event-stream")

    sm = _settings_manager
    gen_settings = {
        "temperature": sm.get("model.temperature", 0.7) if sm else 0.7,
        "top_p":       sm.get("model.top_p", 0.9) if sm else 0.9,
        "min_p":       sm.get("model.min_p", 0.05) if sm else 0.05,
        "max_tokens":  sm.get("model.max_tokens", 2048) if sm else 2048,
    }

    def _gen() -> Generator:
        try:
            for chunk in mm.stream(msgs, gen_settings):
                payload = json.dumps({"choices": [{"delta": {"content": chunk}}]})
                yield f"data: {payload}\n\n"
        except Exception as e:
            err = json.dumps({"choices": [{"delta": {"content": f"\n\n[Error: {e}]"}}]})
            yield f"data: {err}\n\n"
        yield "data: [DONE]\n\n"

    return StreamingResponse(_gen(), media_type="text/event-stream")


def run_in_thread(host: str = "0.0.0.0", port: int = 7891):
    """Start the web UI server in a daemon thread."""
    global _server_thread
    if _server_thread and _server_thread.is_alive():
        return  # already running

    def _run():
        config = uvicorn.Config(_app, host=host, port=port, log_level="error")
        server = uvicorn.Server(config)
        server.run()

    _server_thread = threading.Thread(target=_run, daemon=True)
    _server_thread.start()
    return port
