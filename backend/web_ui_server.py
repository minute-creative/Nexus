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

_app = FastAPI(title="MiniKeep.ai Web Companion")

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
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
<title>MiniKeep.ai</title>
<link rel="icon" type="image/svg+xml" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'%3E%3Crect width='64' height='64' rx='16' fill='%230B0E1D'/%3E%3Cpath d='M32 15 H24 C19 15 15 19 15 24 V40 C15 45 19 49 24 49 H32' fill='none' stroke='%23FFFFFF' stroke-width='5.4' stroke-linecap='round'/%3E%3Cpath d='M32 15 H40 C45 15 49 19 49 24 V40 C49 45 45 49 40 49 H32' fill='none' stroke='%23818CF8' stroke-opacity='0.55' stroke-width='5.4' stroke-linecap='round'/%3E%3Crect x='28.5' y='23' width='7' height='18' rx='3.5' fill='%2367E8F9'/%3E%3C/svg%3E">
<style>
:root{
  --void:#07070A;--canvas:#0B0B10;--surface:#12131B;--elevated:#181A25;
  --input:#101119;--user:#15182B;--user-b:rgba(129,140,248,0.28);
  --border:#212332;--border-strong:#2F3349;--ink:#F3F4F8;--muted:#9CA0B6;--dim:#5E6278;
  --violet:#8B5CF6;--cyan:#22D3EE;--orchid:#EC4899;--coral:#F97316;--code:#07080D;
  --think-bg:rgba(34,211,238,0.08);--ok:#34D399;--err:#FB7185;
}
body.light{
  --void:#EAECF4;--canvas:#F5F6FA;--surface:#FFFFFF;--elevated:#FFFFFF;
  --input:#FFFFFF;--user:#EEF0FF;--user-b:rgba(99,102,241,0.25);
  --border:#DCE0EC;--border-strong:#C5CBE0;--ink:#0F172A;--muted:#475569;--dim:#94A3B8;
  --violet:#6D28D9;--cyan:#0284C7;--orchid:#C026D3;--coral:#EA580C;--code:#F1F5F9;
  --think-bg:rgba(2,132,199,0.08);--ok:#059669;--err:#E11D48;
}
*{box-sizing:border-box;margin:0;padding:0}
body{font-family:system-ui,-apple-system,"Segoe UI",sans-serif;background:var(--canvas);color:var(--ink);height:100dvh;display:flex;flex-direction:column;-webkit-font-smoothing:antialiased}
header{padding:10px 18px;border-bottom:1px solid var(--border);background:var(--surface);display:flex;align-items:center;gap:10px;flex-shrink:0}
.brand{display:flex;align-items:center;gap:10px;text-decoration:none;color:var(--ink)}
.wm{font-size:17px;font-weight:700;letter-spacing:-0.04em}
.wm span{color:var(--violet)}
.spacer{flex:1}
.pill{display:inline-flex;align-items:center;gap:7px;padding:4px 10px;border-radius:999px;border:1px solid var(--border);background:var(--input);font-size:12px;color:var(--muted);font-family:ui-monospace,"Cascadia Code",Consolas,monospace}
.dot{width:7px;height:7px;border-radius:50%;background:var(--dim)}
.dot.ok{background:var(--ok)}.dot.err{background:var(--err)}
.hdr-btn{background:var(--elevated);color:var(--muted);border:1px solid var(--border-strong);border-radius:8px;padding:6px 11px;font-size:12px;font-weight:600;cursor:pointer;height:32px}
.hdr-btn:hover{color:var(--ink);border-color:var(--violet)}
#stage{flex:1;overflow-y:auto;padding:22px 16px}
#chat{max-width:780px;margin:0 auto;display:flex;flex-direction:column;gap:16px}
.welcome{margin:auto;max-width:540px;text-align:center;padding:36px 20px;display:flex;flex-direction:column;align-items:center;gap:12px}
.welcome h2{font-size:24px;font-weight:700;letter-spacing:-0.035em}
.welcome p{font-size:14px;color:var(--muted);line-height:1.55}
.chips{display:flex;flex-wrap:wrap;justify-content:center;gap:8px;margin-top:8px}
.chip{background:var(--surface);color:var(--ink);border:1px solid var(--border);border-radius:10px;padding:8px 13px;font-size:12.5px;cursor:pointer}
.chip:hover{border-color:var(--violet);background:var(--elevated)}
.turn-user{display:flex;justify-content:flex-end}
.bubble-user{max-width:84%;background:var(--user);border:1px solid var(--user-b);padding:11px 15px;border-radius:16px 16px 4px 16px;font-size:14.5px;line-height:1.58;white-space:pre-wrap;word-break:break-word}
.turn-ai{display:flex;gap:12px;align-items:flex-start}
.avatar{flex-shrink:0;margin-top:2px}
.ai-body{flex:1;min-width:0;display:flex;flex-direction:column;gap:8px;font-size:14.5px;line-height:1.62}
.think{border-left:2px solid var(--cyan);background:var(--think-bg);border-radius:0 8px 8px 0;padding:8px 12px}
.think summary{cursor:pointer;font-size:12px;font-weight:600;color:var(--cyan);user-select:none}
.think pre{margin-top:6px;background:transparent;border:none;padding:0;color:var(--muted);font-family:inherit;font-size:12.5px;white-space:pre-wrap}
.ai-text{white-space:pre-wrap;word-break:break-word}
.code-wrap{background:var(--code);border:1px solid var(--border);border-radius:10px;overflow:hidden;margin:6px 0}
.code-hdr{display:flex;justify-content:space-between;align-items:center;padding:5px 12px;background:var(--elevated);border-bottom:1px solid var(--border);font-size:11.5px;color:var(--muted);font-family:ui-monospace,Consolas,monospace}
.code-copy{background:transparent;border:none;color:var(--ink);font-size:11.5px;cursor:pointer;padding:2px 6px}
.code-wrap pre{padding:12px;overflow-x:auto;font-family:ui-monospace,"Cascadia Code",Consolas,monospace;font-size:13px;line-height:1.5;color:var(--ink)}
code.inline{background:var(--elevated);border:1px solid var(--border);border-radius:5px;padding:1px 5px;font-family:ui-monospace,Consolas,monospace;font-size:13px;color:var(--cyan)}
.turn-actions{display:flex;gap:8px;margin-top:2px}
.act-btn{background:transparent;border:none;color:var(--dim);font-size:12px;cursor:pointer;padding:2px 6px;border-radius:6px}
.act-btn:hover{color:var(--ink);background:var(--elevated)}
#composer-wrap{border-top:1px solid var(--border);background:var(--surface);padding:12px 16px calc(12px + env(safe-area-inset-bottom));flex-shrink:0}
.composer{max-width:780px;margin:0 auto;background:var(--input);border:1px solid var(--border-strong);border-radius:14px;padding:8px 10px 8px 14px;display:flex;align-items:flex-end;gap:10px}
.composer:focus-within{border-color:var(--violet)}
#input{flex:1;background:transparent;border:none;color:var(--ink);font-family:inherit;font-size:14.5px;resize:none;min-height:24px;max-height:180px;padding:6px 0;outline:none;line-height:1.45}
#input::placeholder{color:var(--dim)}
.cta{background:linear-gradient(135deg,#6366F1 0%,#8B5CF6 52%,#EC4899 100%);color:#fff;border:none;border-radius:10px;padding:0 18px;height:36px;cursor:pointer;font-size:13px;font-weight:600;box-shadow:0 4px 14px rgba(139,92,246,0.28);flex-shrink:0}
.cta:hover{filter:brightness(1.08)}
.cta.stop{background:rgba(251,113,133,0.16);color:#FB7185;border:1px solid rgba(251,113,133,0.45);box-shadow:none}
#gate{position:fixed;inset:0;background:rgba(7,7,10,0.92);display:flex;align-items:center;justify-content:center;padding:20px;z-index:20}
#gate.hidden{display:none}
.gate-card{width:100%;max-width:380px;background:var(--surface);border:1px solid var(--border-strong);border-radius:18px;padding:26px 24px;text-align:center;display:flex;flex-direction:column;gap:14px}
.gate-card h2{font-size:19px;font-weight:700;letter-spacing:-0.03em}
.gate-card p{font-size:13px;color:var(--muted);line-height:1.5}
.tok-row{display:flex;align-items:center;background:var(--input);border:1px solid var(--border-strong);border-radius:10px;padding:0 10px;height:42px}
.tok-row input{flex:1;background:transparent;border:none;color:var(--ink);font-family:ui-monospace,Consolas,monospace;font-size:13px;outline:none;min-width:0}
.tok-show{background:transparent;border:none;color:var(--muted);font-size:12px;cursor:pointer}
#gate-err{color:var(--err);font-size:12.5px;min-height:16px}
.gate-foot{font-size:11.5px;color:var(--dim);font-family:ui-monospace,Consolas,monospace}
</style>
</head>
<body>
<div id="gate">
  <div class="gate-card">
    <svg width="46" height="46" viewBox="0 0 64 64" style="margin:0 auto">
      <defs>
        <linearGradient id="gBg" x1="0" y1="0" x2="1" y2="1"><stop offset="0%" stop-color="#171D35"/><stop offset="100%" stop-color="#080910"/></linearGradient>
        <linearGradient id="gCore" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="#67E8F9"/><stop offset="100%" stop-color="#F0ABFC"/></linearGradient>
      </defs>
      <rect width="64" height="64" rx="16" fill="url(#gBg)" stroke="rgba(167,139,250,0.32)" stroke-width="1.4"/>
      <path d="M32 15 H24 C19 15 15 19 15 24 V40 C15 45 19 49 24 49 H32" fill="none" stroke="#FFFFFF" stroke-width="5.2" stroke-linecap="round"/>
      <path d="M32 15 H40 C45 15 49 19 49 24 V40 C49 45 45 49 40 49 H32" fill="none" stroke="rgba(129,140,248,0.48)" stroke-width="5.2" stroke-linecap="round"/>
      <rect x="28.5" y="23" width="7" height="18" rx="3.5" fill="url(#gCore)"/>
    </svg>
    <h2>Unlock MiniKeep.ai</h2>
    <p>Open MiniKeep.ai on your Windows PC → <b>Settings → API Server</b> to copy your access token.</p>
    <div class="tok-row">
      <input id="token-input" type="password" placeholder="Paste access token" autocomplete="off">
      <button type="button" class="tok-show" onclick="toggleTok()">Show</button>
    </div>
    <button type="button" class="cta" style="height:40px;width:100%" onclick="saveToken()">Connect Workspace</button>
    <div id="gate-err"></div>
    <div class="gate-foot">Localhost / LAN · Constant-time header auth</div>
  </div>
</div>

<header>
  <div class="brand">
    <svg width="26" height="26" viewBox="0 0 64 64">
      <defs>
        <linearGradient id="hBg" x1="0" y1="0" x2="1" y2="1"><stop offset="0%" stop-color="#171D35"/><stop offset="100%" stop-color="#080910"/></linearGradient>
        <linearGradient id="hCore" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="#67E8F9"/><stop offset="100%" stop-color="#F0ABFC"/></linearGradient>
      </defs>
      <rect width="64" height="64" rx="16" fill="url(#hBg)" stroke="rgba(167,139,250,0.32)" stroke-width="1.4"/>
      <path d="M32 15 H24 C19 15 15 19 15 24 V40 C15 45 19 49 24 49 H32" fill="none" stroke="#FFFFFF" stroke-width="5.2" stroke-linecap="round"/>
      <path d="M32 15 H40 C45 15 49 19 49 24 V40 C49 45 45 49 40 49 H32" fill="none" stroke="rgba(129,140,248,0.48)" stroke-width="5.2" stroke-linecap="round"/>
      <rect x="28.5" y="23" width="7" height="18" rx="3.5" fill="url(#hCore)"/>
    </svg>
    <div class="wm">MiniKeep<span>.ai</span></div>
  </div>
  <div class="spacer"></div>
  <span class="pill"><span id="status-dot" class="dot"></span><span id="model-label">Connecting…</span></span>
  <button type="button" class="hdr-btn" onclick="newThread()">+ New</button>
  <button type="button" class="hdr-btn" id="theme-btn" onclick="toggleTheme()">Light</button>
</header>

<main id="stage">
  <div id="chat"></div>
</main>

<div id="composer-wrap">
  <div class="composer">
    <textarea id="input" placeholder="Message MiniKeep.ai… (Enter to send, Shift+Enter for newline)" rows="1"></textarea>
    <button type="button" id="send-btn" class="cta" onclick="send()">Send</button>
  </div>
</div>

<script>
const stage=document.getElementById('stage'),chat=document.getElementById('chat');
const input=document.getElementById('input'),btn=document.getElementById('send-btn');
const gate=document.getElementById('gate'),gateErr=document.getElementById('gate-err');
const dot=document.getElementById('status-dot'),modelLbl=document.getElementById('model-label');
let messages=[],controller=null;
let token=localStorage.getItem('nexus_token')||'';

const AI_ICON=`<svg class="avatar" width="28" height="28" viewBox="0 0 64 64"><rect width="64" height="64" rx="16" fill="url(#hBg)" stroke="rgba(167,139,250,0.3)" stroke-width="1.3"/><path d="M32 15 H24 C19 15 15 19 15 24 V40 C15 45 19 49 24 49 H32" fill="none" stroke="#FFFFFF" stroke-width="5.2" stroke-linecap="round"/><path d="M32 15 H40 C45 15 49 19 49 24 V40 C49 45 45 49 40 49 H32" fill="none" stroke="rgba(129,140,248,0.48)" stroke-width="5.2" stroke-linecap="round"/><rect x="28.5" y="23" width="7" height="18" rx="3.5" fill="url(#hCore)"/></svg>`;

if(localStorage.getItem('mk_web_theme')==='light'){document.body.classList.add('light');document.getElementById('theme-btn').textContent='Obsidian';}
function toggleTheme(){
  const on=document.body.classList.toggle('light');
  localStorage.setItem('mk_web_theme',on?'light':'dark');
  document.getElementById('theme-btn').textContent=on?'Obsidian':'Light';
}
function toggleTok(){const i=document.getElementById('token-input');i.type=i.type==='password'?'text':'password';}
function showGate(msg){gate.classList.remove('hidden');if(msg)gateErr.textContent=msg;}
function hideGate(){gate.classList.add('hidden');gateErr.textContent='';}
function saveToken(){
  const v=document.getElementById('token-input').value.trim();
  if(!v){gateErr.textContent='Enter the token.';return;}
  token=v;localStorage.setItem('nexus_token',v);loadModel();
}
function authHeaders(extra){const h=extra||{};h['X-Nexus-Token']=token;return h;}

async function loadModel(){
  if(!token){showGate();return;}
  try{
    const r=await fetch('/v1/status',{headers:authHeaders()});
    if(r.status===401){localStorage.removeItem('nexus_token');token='';showGate('Invalid token.');return;}
    const d=await r.json();hideGate();
    dot.className='dot '+(d.loaded?'ok':'err');
    modelLbl.textContent=d.model||'No model loaded';
  }catch{dot.className='dot err';modelLbl.textContent='Disconnected';}
}
loadModel();

function renderWelcome(){
  if(messages.length)return;
  chat.innerHTML=`<div class="welcome">
    <svg width="52" height="52" viewBox="0 0 64 64"><rect width="64" height="64" rx="16" fill="url(#hBg)" stroke="rgba(167,139,250,0.32)" stroke-width="1.4"/><path d="M32 15 H24 C19 15 15 19 15 24 V40 C15 45 19 49 24 49 H32" fill="none" stroke="#FFFFFF" stroke-width="5.2" stroke-linecap="round"/><path d="M32 15 H40 C45 15 49 19 49 24 V40 C49 45 45 49 40 49 H32" fill="none" stroke="rgba(129,140,248,0.48)" stroke-width="5.2" stroke-linecap="round"/><rect x="28.5" y="23" width="7" height="18" rx="3.5" fill="url(#hCore)"/></svg>
    <h2>MiniKeep<span style="color:var(--violet)">.ai</span> Web Companion</h2>
    <p>Connected securely to your local Windows workstation. Your prompts and replies stay strictly inside your network.</p>
    <div class="chips">
      <button type="button" class="chip" onclick="useChip('Summarize the pros and cons in 5 crisp bullet points.')">Summarize key points</button>
      <button type="button" class="chip" onclick="useChip('Write a clean Python helper function for ')">Write Python helper</button>
      <button type="button" class="chip" onclick="useChip('Explain this architecture clearly step by step: ')">Explain clearly</button>
    </div>
  </div>`;
}
function useChip(t){input.value=t;input.focus();input.dispatchEvent(new Event('input'));}
function newThread(){if(controller)stop();messages=[];chat.innerHTML='';renderWelcome();}
renderWelcome();

input.addEventListener('keydown',e=>{if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();send();}});
input.addEventListener('input',()=>{input.style.height='auto';input.style.height=Math.min(input.scrollHeight,180)+'px';});

function esc(s){return s.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');}
function formatBody(raw){
  let think='';let body=raw;
  const open=raw.indexOf('<think>');
  if(open>=0){
    const close=raw.indexOf('</think>',open+7);
    if(close>=0){think=raw.slice(open+7,close).trim();body=(raw.slice(0,open)+raw.slice(close+8)).trim();}
    else{think=raw.slice(open+7).trim();body='';}
  }
  const parts=body.split(/```([^\n]*)\n([\s\S]*?)```/g);
  let html='';
  if(think){html+=`<details class="think" open><summary>Reasoning notes</summary><pre>${esc(think)}</pre></details>`;}
  let textHtml='';
  for(let i=0;i<parts.length;i+=3){
    const plain=esc(parts[i]).replace(/`([^`\n]+)`/g,'<code class="inline">$1</code>');
    if(plain)textHtml+=`<div class="ai-text">${plain}</div>`;
    if(i+2<parts.length){
      const lang=esc(parts[i+1].trim()||'code');
      const code=esc(parts[i+2]);
      textHtml+=`<div class="code-wrap"><div class="code-hdr"><span>${lang}</span><button type="button" class="code-copy" onclick="copyCode(this)">Copy</button></div><pre><code>${code}</code></pre></div>`;
    }
  }
  return html+textHtml;
}
function copyCode(b){const txt=b.closest('.code-wrap').querySelector('pre').innerText;navigator.clipboard?.writeText(txt);b.textContent='Copied';setTimeout(()=>b.textContent='Copy',1200);}

function appendUser(text){
  const w=chat.querySelector('.welcome');if(w)w.remove();
  const row=document.createElement('div');row.className='turn-user';
  const b=document.createElement('div');b.className='bubble-user';b.textContent=text;
  row.appendChild(b);chat.appendChild(row);stage.scrollTop=stage.scrollHeight;
}
function appendAssistant(){
  const row=document.createElement('div');row.className='turn-ai';
  row.innerHTML=AI_ICON+'<div class="ai-body"><div class="ai-content"></div></div>';
  chat.appendChild(row);stage.scrollTop=stage.scrollHeight;
  return row.querySelector('.ai-body');
}

async function send(){
  const text=input.value.trim();
  if(!text||controller)return;
  if(!token){showGate();return;}
  input.value='';input.style.height='auto';
  messages.push({role:'user',content:text});
  appendUser(text);
  const bodyEl=appendAssistant();
  const contentEl=bodyEl.querySelector('.ai-content');
  btn.textContent='Stop';btn.classList.add('stop');btn.onclick=stop;
  let buffer='';controller=new AbortController();
  try{
    const resp=await fetch('/stream',{
      method:'POST',headers:authHeaders({'Content-Type':'application/json'}),
      body:JSON.stringify({messages}),signal:controller.signal,
    });
    if(resp.status===401){localStorage.removeItem('nexus_token');token='';stop();showGate('Invalid token.');return;}
    const reader=resp.body.getReader();const dec=new TextDecoder();let buf='';
    while(true){
      const {value,done}=await reader.read();if(done)break;
      buf+=dec.decode(value,{stream:true});
      let idx;
      while((idx=buf.indexOf('\n\n'))>=0){
        const line=buf.slice(0,idx).trim();buf=buf.slice(idx+2);
        if(!line.startsWith('data:'))continue;
        const data=line.slice(5).trim();
        if(data==='[DONE]'){finish(bodyEl,contentEl,buffer);return;}
        try{const d=JSON.parse(data);buffer+=d.choices?.[0]?.delta?.content||'';contentEl.innerHTML=formatBody(buffer);stage.scrollTop=stage.scrollHeight;}catch{}
      }
    }
    finish(bodyEl,contentEl,buffer);
  }catch(e){finish(bodyEl,contentEl,buffer);}
}

function stop(){
  if(controller){controller.abort();controller=null;}
  btn.textContent='Send';btn.classList.remove('stop');btn.onclick=send;
}
function finish(bodyEl,contentEl,text){
  controller=null;
  contentEl.innerHTML=formatBody(text||'No response.');
  if(text){
    messages.push({role:'assistant',content:text});
    const acts=document.createElement('div');acts.className='turn-actions';
    const cp=document.createElement('button');cp.type='button';cp.className='act-btn';cp.textContent='Copy';
    cp.onclick=()=>{navigator.clipboard?.writeText(text);cp.textContent='Copied';setTimeout(()=>cp.textContent='Copy',1200);};
    acts.appendChild(cp);bodyEl.appendChild(acts);
  }
  btn.textContent='Send';btn.classList.remove('stop');btn.onclick=send;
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
