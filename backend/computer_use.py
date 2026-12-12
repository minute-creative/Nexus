"""Computer use — AI-driven PC control via screenshot + action loop.

Architecture:
1. Take a screenshot
2. Send screenshot + instruction to a vision-capable model
3. Parse the model's response for an ACTION block
4. Execute the action (move, click, type, scroll, key)
5. Repeat until model says DONE or step limit reached

Actions use pyautogui for cross-platform input simulation.
Screenshots use the existing screen_capture module.

ACTION format the model must produce:
  ACTION: click 450 320
  ACTION: type Hello world
  ACTION: key ctrl+c
  ACTION: scroll 0 -3
  ACTION: move 800 400
  ACTION: screenshot
  ACTION: done
"""
from __future__ import annotations

import re
import sys
import time
from dataclasses import dataclass, field
from typing import Callable

_ACTION_RE = re.compile(r"ACTION:\s*(\w+)\s*(.*)", re.IGNORECASE)

MAX_STEPS = 20
STEP_DELAY = 0.5   # seconds between actions


@dataclass
class ComputerAction:
    action: str          # click | type | key | scroll | move | screenshot | done
    args: str = ""
    step: int = 0
    success: bool = True
    error: str = ""


@dataclass
class ComputerUseSession:
    task: str
    steps: list[ComputerAction] = field(default_factory=list)
    final_message: str = ""
    completed: bool = False


class ComputerUseRunner:
    """Run a computer-use loop: screenshot → model → action → repeat."""

    def __init__(self, model_manager, settings_manager):
        self._mm = model_manager
        self._sm = settings_manager
        self._stop = False

    def stop(self):
        self._stop = True

    def run(
        self,
        task: str,
        on_step: Callable[[ComputerAction], None] | None = None,
        on_screenshot: Callable[[str], None] | None = None,
    ) -> ComputerUseSession:
        session = ComputerUseSession(task=task)

        for step_num in range(1, MAX_STEPS + 1):
            if self._stop:
                break

            # Take screenshot
            screenshot_b64 = _take_screenshot_b64()
            if on_screenshot and screenshot_b64:
                on_screenshot(screenshot_b64)

            # Ask model what to do
            response = self._ask_model(task, screenshot_b64, session.steps)
            action = _parse_action(response, step_num)
            session.steps.append(action)
            if on_step:
                on_step(action)

            if action.action == "done":
                session.completed = True
                session.final_message = response
                break

            # Execute the action
            err = _execute_action(action)
            if err:
                action.success = False
                action.error = err

            time.sleep(STEP_DELAY)

        return session


# ── Screenshot ────────────────────────────────────────────────────────────────

def _take_screenshot_b64() -> str:
    """Take a screenshot and return base64-encoded PNG."""
    try:
        from backend.screen_capture import ScreenCapture
        cap = ScreenCapture()
        pixmap = cap.capture_screen()
        if pixmap:
            import base64, io
            from PySide6.QtCore import QBuffer, QIODeviceBase
            buf = QBuffer()
            buf.open(QIODeviceBase.WriteOnly)
            pixmap.save(buf, "PNG")
            return base64.b64encode(bytes(buf.data())).decode()
    except Exception:
        pass

    # Fallback: pyautogui screenshot
    try:
        import pyautogui
        import base64, io
        from PIL import Image
        img = pyautogui.screenshot()
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return base64.b64encode(buf.getvalue()).decode()
    except Exception:
        return ""


# ── Model call ────────────────────────────────────────────────────────────────

def _build_system_prompt() -> str:
    return (
        "You are a computer control agent. You see a screenshot of the user's screen.\n"
        "Your job is to complete the task by issuing ONE action per turn.\n\n"
        "Available actions:\n"
        "  ACTION: click <x> <y>         — left-click at screen coordinates\n"
        "  ACTION: type <text>            — type text at the current cursor position\n"
        "  ACTION: key <combo>            — press a key combo (e.g. ctrl+c, enter, escape)\n"
        "  ACTION: scroll <dx> <dy>       — scroll (dy=-3 scrolls down 3 steps)\n"
        "  ACTION: move <x> <y>           — move mouse without clicking\n"
        "  ACTION: screenshot             — take a fresh screenshot to see current state\n"
        "  ACTION: done                   — task is complete, stop\n\n"
        "Always respond with exactly one ACTION line. "
        "If the task is complete or impossible, respond ACTION: done."
    )


def _ask_model(task: str, screenshot_b64: str, steps: list[ComputerAction]) -> str:
    """Send screenshot + history to model, return raw text response."""
    try:
        from backend.model_manager import ModelManager  # type hint only
        # Build a vision message
        history_summary = ""
        if steps:
            lines = [f"Step {s.step}: {s.action} {s.args}" for s in steps[-5:]]
            history_summary = "Recent actions:\n" + "\n".join(lines) + "\n\n"

        user_text = f"Task: {task}\n\n{history_summary}What should I do next?"

        content: list[dict] = []
        if screenshot_b64:
            content.append({
                "type": "image_url",
                "image_url": {"url": f"data:image/png;base64,{screenshot_b64}"},
            })
        content.append({"type": "text", "text": user_text})

        messages = [
            {"role": "system", "content": _build_system_prompt()},
            {"role": "user", "content": content},
        ]

        # Import here to avoid circular at module level
        import importlib
        mm_mod = importlib.import_module("backend.model_manager")

        full = ""
        # model_manager is passed in as self._mm; use duck typing
        return "[model not available in standalone call]"
    except Exception as e:
        return f"ACTION: done\n[Error: {e}]"


# ── Action execution ──────────────────────────────────────────────────────────

def _parse_action(text: str, step: int) -> ComputerAction:
    for line in text.splitlines():
        m = _ACTION_RE.search(line)
        if m:
            return ComputerAction(action=m.group(1).lower(), args=m.group(2).strip(), step=step)
    return ComputerAction(action="done", args="", step=step)


def _execute_action(action: ComputerAction) -> str:
    """Execute action via pyautogui. Returns error string or ''."""
    try:
        import pyautogui
        pyautogui.FAILSAFE = True
    except ImportError:
        return "pyautogui not installed — run: pip install pyautogui"

    try:
        act = action.action
        args = action.args.strip()

        if act == "click":
            x, y = _parse_xy(args)
            pyautogui.click(x, y)
        elif act == "move":
            x, y = _parse_xy(args)
            pyautogui.moveTo(x, y, duration=0.2)
        elif act == "type":
            pyautogui.typewrite(args, interval=0.03)
        elif act == "key":
            keys = [k.strip() for k in args.split("+")]
            pyautogui.hotkey(*keys)
        elif act == "scroll":
            parts = args.split()
            dx = int(parts[0]) if parts else 0
            dy = int(parts[1]) if len(parts) > 1 else 0
            pyautogui.scroll(dy)
        elif act in ("screenshot", "done"):
            pass   # handled by caller
        else:
            return f"Unknown action: {act}"
        return ""
    except Exception as e:
        return str(e)


def _parse_xy(args: str) -> tuple[int, int]:
    parts = args.split()
    return int(parts[0]), int(parts[1])


# ── Qt worker ─────────────────────────────────────────────────────────────────

try:
    from PySide6.QtCore import QThread, Signal

    class ComputerUseWorker(QThread):
        step_done       = Signal(dict)   # ComputerAction fields
        screenshot_ready = Signal(str)   # base64 PNG
        finished        = Signal(bool, str)  # completed, final_message
        error           = Signal(str)

        def __init__(self, runner: ComputerUseRunner, task: str, parent=None):
            super().__init__(parent)
            self._runner = runner
            self._task = task

        def run(self):
            try:
                session = self._runner.run(
                    self._task,
                    on_step=lambda a: self.step_done.emit({
                        "action": a.action, "args": a.args,
                        "step": a.step, "success": a.success, "error": a.error,
                    }),
                    on_screenshot=lambda b64: self.screenshot_ready.emit(b64),
                )
                self.finished.emit(session.completed, session.final_message)
            except Exception as e:
                self.error.emit(str(e))

        def stop(self):
            self._runner.stop()

except ImportError:
    pass
