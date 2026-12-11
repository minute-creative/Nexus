import * as vscode from 'vscode';
import { Message, streamCompletion, checkConnection } from './apiClient';

export class NexusChatViewProvider implements vscode.WebviewViewProvider {
  public static readonly viewType = 'nexusChatView';
  private _view?: vscode.WebviewView;
  private _history: Message[] = [];

  constructor(private readonly _extensionUri: vscode.Uri) {}

  public resolveWebviewView(
    webviewView: vscode.WebviewView,
    _context: vscode.WebviewViewResolveContext,
    _token: vscode.CancellationToken,
  ) {
    this._view = webviewView;
    webviewView.webview.options = {
      enableScripts: true,
      localResourceRoots: [this._extensionUri],
    };
    webviewView.webview.html = this._getHtml();
    webviewView.webview.onDidReceiveMessage(async (msg) => {
      if (msg.type === 'send') {
        await this._handleUserMessage(msg.text);
      } else if (msg.type === 'clear') {
        this._history = [];
        this._view?.webview.postMessage({ type: 'cleared' });
      }
    });
  }

  public async sendMessage(text: string) {
    if (!this._view) return;
    this._view.show(true);
    await this._handleUserMessage(text);
  }

  private async _handleUserMessage(text: string) {
    if (!text.trim()) return;
    this._history.push({ role: 'user', content: text });
    this._view?.webview.postMessage({ type: 'user', text });
    this._view?.webview.postMessage({ type: 'thinking' });

    const connected = await checkConnection();
    if (!connected) {
      this._view?.webview.postMessage({
        type: 'error',
        text: 'Cannot reach Nexus. Make sure Nexus is running on your machine.',
      });
      return;
    }

    this._view?.webview.postMessage({ type: 'assistant_start' });
    let full = '';
    try {
      for await (const token of streamCompletion(this._history)) {
        full += token;
        this._view?.webview.postMessage({ type: 'token', text: token });
      }
      this._history.push({ role: 'assistant', content: full });
      this._view?.webview.postMessage({ type: 'assistant_done' });
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : String(err);
      this._view?.webview.postMessage({ type: 'error', text: msg });
    }
  }

  private _getHtml(): string {
    return `<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline';">
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body { background: var(--vscode-editor-background); color: var(--vscode-editor-foreground); font-family: var(--vscode-font-family); font-size: var(--vscode-font-size); display: flex; flex-direction: column; height: 100vh; }
  #messages { flex: 1; overflow-y: auto; padding: 12px 10px; display: flex; flex-direction: column; gap: 10px; }
  .msg { padding: 8px 12px; border-radius: 8px; max-width: 95%; line-height: 1.5; white-space: pre-wrap; word-break: break-word; }
  .user { background: var(--vscode-button-background); color: var(--vscode-button-foreground); align-self: flex-end; }
  .assistant { background: var(--vscode-editor-inactiveSelectionBackground); align-self: flex-start; }
  .error { background: var(--vscode-inputValidation-errorBackground); color: var(--vscode-inputValidation-errorForeground); align-self: center; font-size: 11px; }
  .thinking { color: var(--vscode-descriptionForeground); font-style: italic; font-size: 11px; align-self: flex-start; }
  #footer { padding: 8px; border-top: 1px solid var(--vscode-panel-border); display: flex; gap: 6px; align-items: flex-end; }
  #input { flex: 1; background: var(--vscode-input-background); color: var(--vscode-input-foreground); border: 1px solid var(--vscode-input-border); border-radius: 4px; padding: 6px 8px; resize: none; font-family: inherit; font-size: inherit; min-height: 36px; max-height: 100px; }
  #send { background: var(--vscode-button-background); color: var(--vscode-button-foreground); border: none; border-radius: 4px; padding: 6px 12px; cursor: pointer; white-space: nowrap; }
  #send:hover { background: var(--vscode-button-hoverBackground); }
  #clear { background: transparent; color: var(--vscode-descriptionForeground); border: none; cursor: pointer; font-size: 11px; padding: 4px; }
</style>
</head>
<body>
<div id="messages"></div>
<div id="footer">
  <textarea id="input" placeholder="Ask Nexus anything…" rows="1"></textarea>
  <button id="send">Send</button>
  <button id="clear">Clear</button>
</div>
<script>
  const vscode = acquireVsCodeApi();
  const msgs = document.getElementById('messages');
  const input = document.getElementById('input');
  const sendBtn = document.getElementById('send');
  const clearBtn = document.getElementById('clear');
  let currentAssistant = null;

  function addMsg(cls, text) {
    const el = document.createElement('div');
    el.className = 'msg ' + cls;
    el.textContent = text;
    msgs.appendChild(el);
    msgs.scrollTop = msgs.scrollHeight;
    return el;
  }

  sendBtn.addEventListener('click', send);
  input.addEventListener('keydown', e => {
    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send(); }
  });
  input.addEventListener('input', () => {
    input.style.height = 'auto';
    input.style.height = Math.min(input.scrollHeight, 100) + 'px';
  });
  clearBtn.addEventListener('click', () => vscode.postMessage({ type: 'clear' }));

  function send() {
    const text = input.value.trim();
    if (!text) return;
    input.value = '';
    input.style.height = '36px';
    vscode.postMessage({ type: 'send', text });
  }

  window.addEventListener('message', e => {
    const msg = e.data;
    if (msg.type === 'user') { addMsg('user', msg.text); }
    else if (msg.type === 'thinking') { addMsg('thinking', '…'); }
    else if (msg.type === 'assistant_start') {
      const thinking = msgs.querySelector('.thinking');
      if (thinking) thinking.remove();
      currentAssistant = addMsg('assistant', '');
    }
    else if (msg.type === 'token' && currentAssistant) {
      currentAssistant.textContent += msg.text;
      msgs.scrollTop = msgs.scrollHeight;
    }
    else if (msg.type === 'assistant_done') { currentAssistant = null; }
    else if (msg.type === 'error') { addMsg('error', '⚠ ' + msg.text); }
    else if (msg.type === 'cleared') { msgs.innerHTML = ''; }
  });
</script>
</body>
</html>`;
  }
}
