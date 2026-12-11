import * as vscode from 'vscode';

export interface Message {
  role: 'system' | 'user' | 'assistant';
  content: string;
}

function getConfig() {
  const cfg = vscode.workspace.getConfiguration('nexus');
  return {
    apiUrl: cfg.get<string>('apiUrl', 'http://localhost:1234/v1'),
    apiKey: cfg.get<string>('apiKey', ''),
    model: cfg.get<string>('model', 'nexus-local'),
    maxTokens: cfg.get<number>('maxTokens', 2048),
  };
}

export async function checkConnection(): Promise<boolean> {
  try {
    const { apiUrl } = getConfig();
    const resp = await fetch(`${apiUrl}/models`, { signal: AbortSignal.timeout(3000) });
    return resp.ok;
  } catch {
    return false;
  }
}

export async function* streamCompletion(
  messages: Message[],
): AsyncGenerator<string> {
  const { apiUrl, apiKey, model, maxTokens } = getConfig();

  const headers: Record<string, string> = { 'Content-Type': 'application/json' };
  if (apiKey) {
    headers['Authorization'] = `Bearer ${apiKey}`;
  }

  const response = await fetch(`${apiUrl}/chat/completions`, {
    method: 'POST',
    headers,
    body: JSON.stringify({
      model,
      messages,
      max_tokens: maxTokens,
      stream: true,
      temperature: 0.7,
    }),
  });

  if (!response.ok || !response.body) {
    throw new Error(`Nexus API error: ${response.status} ${response.statusText}`);
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;

    const lines = decoder.decode(value).split('\n');
    for (const line of lines) {
      if (!line.startsWith('data: ')) continue;
      const data = line.slice(6).trim();
      if (data === '[DONE]') return;
      try {
        const json = JSON.parse(data);
        const token = json.choices?.[0]?.delta?.content ?? '';
        if (token) {
          yield token;
        }
      } catch {
        // skip malformed chunks
      }
    }
  }
}
