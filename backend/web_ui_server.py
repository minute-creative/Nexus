"""Local web UI server — serves a browser-accessible chat interface.

Security model (route C — secure by default):
- Binds to 127.0.0.1 by default (same machine only). LAN access (0.0.0.0) is an
  explicit opt-in the caller passes via `host`, gated by the toggle in the app.
- Every data endpoint (/stream, /v1/status) requires the X-Nexus-Token header to
  match the auto-generated api_server token (constant-time compare). The token is
  shown in the desktop app; a browser must enter it once.
- No permissive CORS. The UI is same-origin, so cross-origin sites cannot call it,
  and the required custom header blocks CSRF (it can't be set cross-origin).
- Conversation messages travel in the POST body, never a GET query string, so they
  never land in server logs, browser history, or proxies.
"""
from __future__ import annotations

import json
import secrets
import threading
from typing import Generator, Optional

from fastapi import FastAPI, Header
from fastapi.responses import HTMLResponse, StreamingResponse, JSONResponse
from pydantic import BaseModel
import uvicorn

_app = FastAPI(title="Nexus Web UI")

_model_manager = None
_settings_manager = None
_server_thread: threading.Thread | None = None


class _StreamReq(BaseModel):
    messages: list


def _check_token(token: Optional[str]) -> bool:
    """Constant-time check of the client token against the configured api key.

    Fails closed: if no key is configured, or the token is missing/wrong, deny.
    """
    sm = _settings_manager
    key = sm.get("api_server.api_key", "") if sm else ""
    if not key or not token:
        return False
    return secrets.compare_digest(str(token), str(key))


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
#bar{padding:12px 20px;border-top:1px solid #27272a;display:flex;gap:8px}
#input{flex:1;background:#18181b;border:1px solid #27272a;border-radius:8px;padding:10px 14px;color:#f4f4f5;font-size:15px;resize:none;min-height:44px;max-height:200px;outline:none}
#input:focus{border-color:#2563eb}
button{background:#2563eb;color:#fff;border:none;border-radius:8px;padding:0 20px;height:44px;cursor:pointer;font-size:14px;font-weight:600}
button:disabled{opacity:.4;cursor:default}
pre{background:#111;border-radius:6px;padding:12px;overflow-x:auto;margin-top:6px}
code{font-family:'Cascadia Code','Consolas',monospace;font-size:13px}
#gate{position:fixed;inset:0;background:#0d0d0fe6;display:flex;align-items:center;justify-content:center;flex-direction:column;gap:12px;z-index:10}
#gate.hidden{display:none}
#gate div{font-size:14px;color:#a1a1aa;max-width:360px;text-align:center}
#token-input{background:#18181b;border:1px solid #3f3f46;border-radius:8px;padding:10px 14px;color:#f4f4f5;width:320px;outline:none}
#gate-err{color:#f87171;font-size:13px;min-height:18px}
</style>
</head>
<body>
<div id="gate">
  <div><b>Access token required</b><br>Open Nexus on your computer → Settings → API Server to copy the token.</div>
  <input id="token-input" type="password" placeholder="Paste access token" autocomplete="off">
  <button onclick="saveToken()">Connect</button>
  <div id="gate-err"></div>
</div>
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
const gate=document.getElementById('gate'),gateErr=document.getElementById('gate-err');
let messages=[],controller=null;
let token=localStorage.getItem('nexus_token')||'';

function showGate(msg){gate.classList.remove('hidden');if(msg)gateErr.textContent=msg;}
function hideGate(){gate.classList.add('hidden');}

function saveToken(){
  const v=document.getElementById('token-input').value.trim();
  if(!v){gateErr.textContent='Enter the token.';return;}
  token=v;localStorage.setItem('nexus_token',v);
  loadModel();
}

function authHeaders(extra){
  const h=extra||{};
  h['X-Nexus-Token']=token;
  return h;
}

async function loadModel(){
  if(!token){showGate();return;}
  try{
    const r=await fetch('/v1/status',{headers:authHeaders()});
    if(r.status===401){localStorage.removeItem('nexus_token');token='';showGate('Invalid token.');return;}
    const d=await r.json();
    hideGate();
    document.getElementById('model-label').textContent=d.model||'No model loaded';
  }catch{document.getElementById('model-label').textContent='Disconnected';}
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
  d.className='msg '+role;d.textContent=text;
  chat.appendChild(d);chat.scrollTop=chat.scrollHeight;
  return d;
}

async function send(){
  const text=input.value.trim();
  if(!text||controller)return;
  if(!token){showGate();return;}
  input.value='';input.style.height='auto';
  messages.push({role:'user',content:text});
  appendMsg('user',text);
  const aEl=appendMsg('assistant','');
  btn.textContent='Stop';btn.onclick=stop;
  let buffer='';
  controller=new AbortController();
  try{
    const resp=await fetch('/stream',{
      method:'POST',
      headers:authHeaders({'Content-Type':'application/json'}),
      body:JSON.stringify({messages}),
      signal:controller.signal,
    });
    if(resp.status===401){localStorage.removeItem('nexus_token');token='';stop();showGate('Invalid token.');return;}
    const reader=resp.body.getReader();const dec=new TextDecoder();let buf='';
    while(true){
      const {value,done}=await reader.read();
      if(done)break;
      buf+=dec.decode(value,{stream:true});
      let idx;
      while((idx=buf.indexOf('\n\n'))>=0){
        const line=buf.slice(0,idx).trim();buf=buf.slice(idx+2);
        if(!line.startsWith('data:'))continue;
        const data=line.slice(5).trim();
        if(data==='[DONE]'){finish(aEl,buffer);return;}
        try{const d=JSON.parse(data);buffer+=d.choices?.[0]?.delta?.content||'';aEl.textContent=buffer;chat.scrollTop=chat.scrollHeight;}catch{}
      }
    }
    finish(aEl,buffer);
  }catch(e){finish(aEl,buffer);}
}

function stop(){
  if(controller){controller.abort();controller=null;}
  btn.textContent='Send';btn.onclick=send;
}

function finish(el,text){
  controller=null;
  if(text)messages.push({role:'assistant',content:text});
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
async def status(x_nexus_token: Optional[str] = Header(None)):
    if not _check_token(x_nexus_token):
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    mm = _model_manager
    if mm and mm.is_loaded():
        return {"model": mm.model_name(), "loaded": True}
    return {"model": None, "loaded": False}


@_app.post("/stream")
async def stream(req: _StreamReq, x_nexus_token: Optional[str] = Header(None)):
    if not _check_token(x_nexus_token):
        return JSONResponse({"error": "unauthorized"}, status_code=401)

    msgs = req.messages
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


def run_in_thread(host: str = "127.0.0.1", port: int = 7891):
    """Start the web UI server in a daemon thread.

    Defaults to 127.0.0.1 (this machine only). Pass host="0.0.0.0" to expose on the
    LAN — only when the user explicitly enables LAN access; it stays token-gated.
    """
    global _server_thread
    if _server_thread and _server_thread.is_alive():
        return port

    def _run():
        config = uvicorn.Config(_app, host=host, port=port, log_level="error")
        server = uvicorn.Server(config)
        server.run()

    _server_thread = threading.Thread(target=_run, daemon=True)
    _server_thread.start()
    return port
