import base64
import json
import re
from typing import Optional, Callable

from PySide6.QtCore import QThread, Signal

AGENT_SYSTEM = """You are a browser automation agent. Control the browser by responding with JSON action objects.

Available actions:
- {"action": "navigate", "url": "https://..."}
- {"action": "click", "selector": "css-selector"}
- {"action": "type", "selector": "css-selector", "text": "text to type"}
- {"action": "scroll", "direction": "down", "amount": 300}
- {"action": "snapshot"}  — take a screenshot and read page text
- {"action": "done", "result": "summary of what was accomplished"}

Respond with ONLY a JSON object. No explanation. After each action you will receive a screenshot and page state.
Think carefully about what you see before acting. Use snapshot frequently to check state."""


class BrowserTool:
    def __init__(self):
        self._page = None
        self._browser = None
        self._playwright = None

    def start(self):
        from playwright.sync_api import sync_playwright
        self._playwright = sync_playwright().start()
        self._browser = self._playwright.chromium.launch(headless=False)
        context = self._browser.new_context()
        self._page = context.new_page()

    def stop(self):
        if self._browser:
            self._browser.close()
        if self._playwright:
            self._playwright.stop()
        self._page = None
        self._browser = None
        self._playwright = None

    def is_running(self) -> bool:
        return self._page is not None

    def navigate(self, url: str):
        if self._page:
            self._page.goto(url, timeout=15000)

    def click(self, selector: str):
        if self._page:
            self._page.click(selector, timeout=5000)

    def type_text(self, selector: str, text: str):
        if self._page:
            self._page.fill(selector, text)

    def scroll(self, direction: str = "down", amount: int = 300):
        if self._page:
            dy = amount if direction == "down" else -amount
            self._page.evaluate(f"window.scrollBy(0, {dy})")

    def get_text(self) -> str:
        if self._page:
            try:
                return self._page.inner_text("body")[:8000]
            except Exception:
                return ""
        return ""

    def screenshot_b64(self) -> str:
        if self._page:
            try:
                data = self._page.screenshot(type="png")
                return base64.b64encode(data).decode()
            except Exception:
                return ""
        return ""

    def snapshot(self) -> dict:
        if not self._page:
            return {"url": "", "title": "", "text": "", "screenshot_b64": ""}
        return {
            "url": self._page.url,
            "title": self._page.title(),
            "text": self.get_text(),
            "screenshot_b64": self.screenshot_b64(),
        }

    def run_agent(self, goal: str, model_manager, gen_settings: dict,
                  on_step: Optional[Callable] = None, max_steps: int = 12) -> str:
        if not self.is_running():
            self.start()

        messages = [
            {"role": "system", "content": AGENT_SYSTEM},
            {"role": "user", "content": f"Goal: {goal}\n\nTake the first action now."},
        ]

        result_summary = ""
        for step in range(max_steps):
            response = model_manager.complete(messages, gen_settings)
            if on_step:
                on_step(step + 1, response)

            try:
                action = json.loads(response.strip())
            except json.JSONDecodeError:
                import re
                m = re.search(r"\{.*\}", response, re.DOTALL)
                if m:
                    try:
                        action = json.loads(m.group())
                    except Exception:
                        break
                else:
                    break

            act = action.get("action", "")
            if act == "done":
                result_summary = action.get("result", "Task completed.")
                break
            elif act == "navigate":
                try:
                    self.navigate(action.get("url", ""))
                except Exception as e:
                    messages.append({"role": "user", "content": f"Navigation error: {e}"})
                    continue
            elif act == "click":
                try:
                    self.click(action.get("selector", ""))
                except Exception as e:
                    messages.append({"role": "user", "content": f"Click error: {e}"})
                    continue
            elif act == "type":
                try:
                    self.type_text(action.get("selector", ""), action.get("text", ""))
                except Exception as e:
                    messages.append({"role": "user", "content": f"Type error: {e}"})
                    continue
            elif act == "scroll":
                self.scroll(action.get("direction", "down"), action.get("amount", 300))
            elif act == "snapshot":
                pass

            snap = self.snapshot()
            messages.append({"role": "assistant", "content": response})
            messages.append({
                "role": "user",
                "content": (
                    f"Page: {snap['url']}\nTitle: {snap['title']}\n"
                    f"Text (first 2000 chars):\n{snap['text'][:2000]}\n\nWhat is your next action?"
                ),
            })

        return result_summary or "Agent finished."


class BrowserAgentWorker(QThread):
    step_done = Signal(int, str)
    finished = Signal(str)
    error = Signal(str)

    def __init__(self, browser_tool: BrowserTool, goal: str, model_manager, gen_settings: dict):
        super().__init__()
        self._browser = browser_tool
        self._goal = goal
        self._mm = model_manager
        self._gen = gen_settings
        self._stop = False

    def stop(self):
        self._stop = True

    def run(self):
        try:
            def on_step(n, action):
                if self._stop:
                    raise InterruptedError("Stopped by user")
                self.step_done.emit(n, action)

            result = self._browser.run_agent(self._goal, self._mm, self._gen, on_step=on_step)
            self.finished.emit(result)
        except InterruptedError:
            self.finished.emit("Stopped.")
        except Exception as e:
            self.error.emit(str(e))


# ── Web Page Reader ──────────────────────────────────────────────────────────

class WebPageReader:
    """Fetch a URL and return clean readable text, no browser required."""

    _STRIP_TAGS = re.compile(r"<(script|style|nav|footer|header|aside)[^>]*>.*?</\1>", re.S | re.I)
    _TAGS = re.compile(r"<[^>]+>")
    _MULTI_NL = re.compile(r"\n{3,}")

    def __init__(self, max_chars: int = 12_000):
        self.max_chars = max_chars

    def fetch(self, url: str, timeout: int = 15) -> dict:
        """Return {"url", "title", "text", "error"}.  error is "" on success."""
        import httpx
        try:
            headers = {"User-Agent": "Mozilla/5.0 (compatible; Nexus/1.0)"}
            resp = httpx.get(url, headers=headers, timeout=timeout, follow_redirects=True)
            resp.raise_for_status()
        except Exception as e:
            return {"url": url, "title": "", "text": "", "error": str(e)}

        html = resp.text
        title = ""
        m = re.search(r"<title[^>]*>(.*?)</title>", html, re.S | re.I)
        if m:
            title = re.sub(r"\s+", " ", self._TAGS.sub("", m.group(1))).strip()

        # Strip noisy sections, then all tags
        cleaned = self._STRIP_TAGS.sub("", html)
        text = self._TAGS.sub(" ", cleaned)
        # Decode HTML entities
        import html as html_lib
        text = html_lib.unescape(text)
        # Collapse whitespace
        text = re.sub(r"[ \t]+", " ", text)
        text = self._MULTI_NL.sub("\n\n", re.sub(r" *\n *", "\n", text)).strip()

        return {
            "url": resp.url,
            "title": title,
            "text": text[: self.max_chars],
            "error": "",
        }

    def to_prompt(self, url: str) -> str:
        """Fetch URL and format as a system-prompt-ready block."""
        result = self.fetch(url)
        if result["error"]:
            return f"[Could not fetch {url}: {result['error']}]"
        header = f"[Web page: {result['title'] or result['url']}]\n"
        return header + result["text"]
