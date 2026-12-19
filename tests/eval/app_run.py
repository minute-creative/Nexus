"""Run the whole app: memory without a model, then a real chat and a real comparison.

    python tests/eval/app_run.py [model_a.gguf model_b.gguf] [--shots folder]

Use a throwaway home folder (HOME and USERPROFILE), because it creates chats.
"""
from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import psutil
from PySide6.QtCore import QEvent
from PySide6.QtWidgets import QApplication, QMessageBox

from backend import crash_reporter
from backend.context_manager import ContextManager
from backend.mcp_client import MCPManager
from backend.model_manager import ModelManager
from backend.project_system import ProjectManager
from config.settings_manager import SettingsManager
from ui.main_window import MainWindow
from ui.theme import app_stylesheet, load_fonts

LIMIT_MB = 300


def main():
    p = argparse.ArgumentParser()
    p.add_argument("models", nargs="*")
    p.add_argument("--shots")
    a = p.parse_args()
    app = QApplication([])
    crash_reporter.clear_crash_report()

    def popup(box, *texts):
        # Nobody is there to press OK, so a pop-up would hang the run.
        print("POP-UP:", box.text() if isinstance(box, QMessageBox) else texts, flush=True)
        os._exit(1)

    QMessageBox.exec = QMessageBox.warning = QMessageBox.critical = popup
    load_fonts()
    app.setStyleSheet(app_stylesheet("dark", "#8B5CF6", 14))
    settings = SettingsManager()
    settings.set("first_run_complete", True)
    model = ModelManager()
    window = MainWindow(model, settings, ContextManager(), MCPManager(), ProjectManager(settings.base_dir))
    window.resize(1360, 860)
    window.show()
    peak = 0

    def spin(seconds=0.0, until=None, timeout=300):
        end = time.monotonic() + (timeout if until else seconds)
        while time.monotonic() < end and not (until and until()):
            app.processEvents()
            # Deleted widgets are only freed here, because this is not the normal event loop.
            app.sendPostedEvents(None, QEvent.DeferredDelete)
            time.sleep(0.01)
        assert not until or until(), "timed out"

    def note(label):
        nonlocal peak
        mb = psutil.Process().memory_info().rss / 2 ** 20
        peak = max(peak, mb)
        print(f"{label}: {mb:.0f} MB", flush=True)

    def shot(widget, name):
        if a.shots:
            Path(a.shots).mkdir(parents=True, exist_ok=True)
            spin(0.4)
            widget.grab().save(str(Path(a.shots) / f"{name}.png"))

    spin(5)
    note("window open")
    shot(window, "welcome")
    conv = settings.new_conversation()
    conv["title"] = "Long chat"
    text = "Here is a paragraph with **bold** text and a list.\n\n- one\n- two\n\n```python\nprint('hi')\n```\n" * 3
    conv["messages"] = [{"role": "user" if i % 2 == 0 else "assistant", "content": text} for i in range(200)]
    conv["messages_by_branch"]["main"] = conv["messages"]
    window._all_convs[conv["id"]] = conv
    window._load_conversation(conv["id"])
    spin(3)
    note("with a chat of 200 messages open")
    shot(window, "long-chat")
    dialog = window._build_settings_dialog()
    dialog.select_tab("Agent Changes")
    dialog.show()
    spin(2)
    note("with Settings open too")
    shot(dialog, "agent-changes")
    dialog.close()
    ok = peak <= LIMIT_MB
    print(f"{'PASS' if ok else 'FAIL'}: {peak:.0f} MB of {LIMIT_MB} MB without a model", flush=True)

    if a.models:
        window._new_chat()
        window._load_model_with_autotune(a.models[0])
        spin(until=model.is_loaded)
        spin(1)
        note("with the model")
        chat = window.chat
        for question in ("In two sentences, why is the sky blue?", "Now say it for a child."):
            chat.send_message(question)
            spin(until=lambda: chat._turn is None, timeout=120)
            assert window._conv["messages"][-1]["role"] == "assistant", "no reply was stored"
            print(f"  asked: {question}\n  reply: {window._conv['messages'][-1]['content'][:160]!r}\n  read {model.last_read}")
        spin(8)
        print("  title:", window._conv["title"])
        shot(window, "chat")
        ok = ok and "sky" in str(window._conv["messages"]).lower()
    if len(a.models) > 1:
        window._open_compare()
        compare = window._compare_window
        compare.set_models(a.models)
        compare._input.setText("Name three uses for baking soda. Keep it short.")
        compare._send()
        spin(until=lambda: not compare.is_running())
        for pane in compare._panes:
            print(f"  {pane.combo.currentText()}: {pane.status.text()}\n    {pane.output.toPlainText()[:140]!r}")
        shot(compare, "compare")
        back = model.current_path() == a.models[0]
        ok = ok and back and all(p.output.toPlainText() for p in compare._panes)
        print("  chat model is back:", back)
    print("ALL PASS" if ok else "FAILED")
    sys.stdout.flush()
    os._exit(0 if ok else 1)


if __name__ == "__main__":
    main()
