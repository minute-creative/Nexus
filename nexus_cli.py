#!/usr/bin/env python3
"""Nexus CLI — talk to your local Nexus instance from the terminal.

Usage:
    nexus_cli.py "explain this error"
    echo "some code" | nexus_cli.py "what does this do?"
    nexus_cli.py --model llama --stream "write a haiku"
    nexus_cli.py --list-models
"""
from __future__ import annotations

import argparse
import json
import sys

import httpx

BASE = "http://localhost:1234/v1"


def list_models(client: httpx.Client) -> None:
    resp = client.get(f"{BASE}/models", timeout=5)
    resp.raise_for_status()
    models = resp.json().get("data", [])
    if not models:
        print("No models loaded. Open Nexus and load a model first.")
        return
    for m in models:
        print(m["id"])


def chat(client: httpx.Client, prompt: str, model: str | None, stream: bool) -> None:
    messages = [{"role": "user", "content": prompt}]
    payload: dict = {"messages": messages, "stream": stream}
    if model:
        payload["model"] = model

    if stream:
        with client.stream("POST", f"{BASE}/chat/completions", json=payload, timeout=120) as resp:
            resp.raise_for_status()
            for line in resp.iter_lines():
                if not line or line == "data: [DONE]":
                    continue
                if line.startswith("data: "):
                    try:
                        chunk = json.loads(line[6:])
                        delta = chunk["choices"][0]["delta"].get("content", "")
                        if delta:
                            print(delta, end="", flush=True)
                    except (json.JSONDecodeError, KeyError):
                        pass
        print()  # newline after stream ends
    else:
        resp = client.post(f"{BASE}/chat/completions", json=payload, timeout=120)
        resp.raise_for_status()
        content = resp.json()["choices"][0]["message"]["content"]
        print(content)


def main() -> None:
    global BASE
    parser = argparse.ArgumentParser(
        prog="nexus",
        description="Chat with your local Nexus AI from the terminal.",
    )
    parser.add_argument("prompt", nargs="?", help="Prompt to send")
    parser.add_argument("--model", "-m", help="Model ID to use")
    parser.add_argument("--stream", "-s", action="store_true", default=True,
                        help="Stream output (default: on)")
    parser.add_argument("--no-stream", dest="stream", action="store_false")
    parser.add_argument("--list-models", "-l", action="store_true",
                        help="List available models and exit")
    parser.add_argument("--url", default=BASE, help="Nexus API base URL")
    args = parser.parse_args()

    BASE = args.url.rstrip("/")

    # Read stdin if piped
    stdin_text = ""
    if not sys.stdin.isatty():
        stdin_text = sys.stdin.read().strip()

    with httpx.Client() as client:
        if args.list_models:
            try:
                list_models(client)
            except httpx.ConnectError:
                print("Cannot connect to Nexus at", BASE, file=sys.stderr)
                print("Make sure Nexus is running with the API server enabled.", file=sys.stderr)
                sys.exit(1)
            return

        if not args.prompt and not stdin_text:
            parser.print_help()
            sys.exit(1)

        # Combine stdin + prompt
        if stdin_text and args.prompt:
            prompt = f"{stdin_text}\n\n{args.prompt}"
        elif stdin_text:
            prompt = stdin_text
        else:
            prompt = args.prompt

        try:
            chat(client, prompt, args.model, args.stream)
        except httpx.ConnectError:
            print("Cannot connect to Nexus at", BASE, file=sys.stderr)
            print("Make sure Nexus is running with the API server enabled.", file=sys.stderr)
            sys.exit(1)
        except httpx.HTTPStatusError as e:
            print(f"API error {e.response.status_code}: {e.response.text}", file=sys.stderr)
            sys.exit(1)


if __name__ == "__main__":
    main()
