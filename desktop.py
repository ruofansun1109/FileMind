"""Minimal platform adapter. UI resources are bundled, with no HTTP server."""

import ctypes
import json
import os
from pathlib import Path
import sys
import subprocess
import webview
from webview.dom import DOMEventHandler
from backend.service import Service, ASSETS


class Bridge:
    def __init__(self, engine):
        self._engine = engine
        self._window = None

    def _choose(self):
        selected = self._window.create_file_dialog(webview.FileDialog.FOLDER, allow_multiple=False)
        return selected[0] if selected else None

    def call(self, action, payload):
        try:
            if action == "reveal":
                current = self._engine._selected(payload)
                path = current["root"]
                if not path.is_dir():
                    raise ValueError("目录不存在，请重新选择。")
                if sys.platform == "win32":
                    os.startfile(str(path))
                else:
                    subprocess.Popen(
                        ["open" if sys.platform == "darwin" else "xdg-open", str(path)]
                    )
                return {"ok": True, "value": True}
            return {"ok": True, "value": self._engine.dispatch(action, payload, self._choose)}
        except PermissionError:
            error = "没有访问权限。请关闭占用文件的程序，或选择其他文件夹。"
        except FileNotFoundError:
            error = "找不到文件或目录，请重新扫描。"
        except ValueError as err:
            error = str(err)
        except OSError as err:
            error = f"无法访问文件。{err.strerror or '请检查目录权限和磁盘空间。'}"
        except Exception:
            error = "操作未完成，请检查历史记录和目录状态后重试。"
        return {"ok": False, "error": error}

    def _dropped(self, event):
        files = event.get("dataTransfer", {}).get("files", [])
        path = files[0].get("pywebviewFullPath") if len(files) == 1 else None
        token = self._engine.dropped(path) if path and Path(path).is_dir() else ""
        self._window.run_js(
            "window.dispatchEvent(new CustomEvent('folderdrop',{detail:" + json.dumps(token) + "}))"
        )

    def _ready(self):
        self._window.dom.body.on("drop", DOMEventHandler(self._dropped, prevent_default=True))


def start(service=None, test=None):
    width, height = 1100, 750
    if sys.platform == "win32":
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("FileMind.Local.Organizer")
        from ctypes import wintypes

        user = ctypes.windll.user32
        user.SetProcessDPIAware()
        bounds = wintypes.RECT()
        if user.SystemParametersInfoW(48, 0, ctypes.byref(bounds), 0):
            scale = user.GetDpiForSystem() / 96 if hasattr(user, "GetDpiForSystem") else 1
            width = max(790, min(width, int((bounds.right - bounds.left) / scale) - 32))
            height = max(550, min(height, int((bounds.bottom - bounds.top) / scale) - 28))
    bridge = Bridge(service or Service())
    html = (ASSETS / "dist/index.html").read_text(encoding="utf-8")
    icon = ASSETS / "dist/FileMind.ico"
    window = webview.create_window(
        "FileMind",
        html=html,
        js_api=bridge,
        width=width,
        height=height,
        min_size=(790, 550),
        hidden=bool(test),
        text_select=True,
        background_color="#ffffff",
    )
    bridge._window = window
    window.events.loaded += bridge._ready
    window.events.closing += lambda: not bridge._engine.working
    if test:
        window.events.loaded += lambda: test(window)
    webview.start(
        gui="edgechromium" if sys.platform == "win32" else None,
        icon=str(icon) if os.name == "nt" else None,
        private_mode=True,
    )


if __name__ == "__main__":
    if "--self-test" in sys.argv:
        from tests.native import smoke

        raise SystemExit(smoke(start))
    start()
