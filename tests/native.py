"""Smoke test using an isolated data directory and real WebView, without a network server."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import time
import tempfile
import traceback
from backend.service import Service

success = False


def check(window):
    global success
    js = window.evaluate_js

    def wait(expression):
        until = time.time() + 12
        while time.time() < until:
            if js(expression):
                return
            time.sleep(0.13)
        raise AssertionError((expression, js("document.body.innerText")))

    def click(selector):
        wait(f"document.querySelector('{selector}')!=null")
        js(f"document.querySelector('{selector}').click()")

    try:
        wait("document.querySelector('.sample')!=null")
        print("Home ready", flush=True)
        click(".sample")
        wait("document.querySelectorAll('tbody tr').length===8")
        print("Preview ready", flush=True)
        click("tbody tr:first-child td:nth-child(2)")
        wait("document.querySelector('dialog pre')?.innerText.includes('采购清单')")
        click("dialog .dialog-head button")
        time.sleep(0.3)
        click(".bottom .primary")
        wait("document.querySelectorAll('.confirm-list>div').length===8")
        click("dialog .actions .primary")
        wait("document.querySelector('.report')?.innerText.includes('已整理 8')")
        print("Applied to sample files", flush=True)
        click("dialog .actions .primary")
        click("nav button:nth-child(3)")
        click("details summary button")
        click("dialog .actions .primary")
        wait("document.querySelector('.report')?.innerText.includes('已恢复 8')")
        assert engine.dispatch("history")[0]["remaining"] == 0
        print("Undo OK", flush=True)
        success = True
    except Exception:
        if sys.stderr:
            traceback.print_exc()
    finally:
        window.destroy()


def smoke(start):
    global engine
    with tempfile.TemporaryDirectory() as tmp:
        engine = Service(tmp)
        start(engine, check)
    return 0 if success else 1


if __name__ == "__main__":
    from desktop import start

    sys.exit(smoke(start))
