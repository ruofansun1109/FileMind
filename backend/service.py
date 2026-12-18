"""The desktop view holds proposals. Only this service holds actual snapshots and paths."""

from __future__ import annotations
import json
import os
import shutil
import stat
import sys
import threading
import uuid
from pathlib import Path
from . import analysis, rules
from .transactions import Store, snapshot, preview_errors

ASSETS = Path(__file__).resolve().parent.parent


def data_dir():
    if sys.platform == "win32":
        return Path(os.getenv("LOCALAPPDATA", Path.home() / "AppData/Local")) / "FileMind"
    if sys.platform == "darwin":
        return Path.home() / "Library/Application Support/FileMind"
    return Path(os.getenv("XDG_DATA_HOME", Path.home() / ".local/share")) / "FileMind"


def locations():
    dirs = {key: Path.home() / key for key in ("Downloads", "Desktop", "Documents")}
    if os.name == "nt":
        import winreg

        try:
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders",
            ) as key:
                for folder, val in zip(
                    dirs, ["{374DE290-123F-4565-9164-39C4925E467B}", "Desktop", "Personal"]
                ):
                    try:
                        dirs[folder] = Path(os.path.expandvars(winreg.QueryValueEx(key, val)[0]))
                    except OSError:
                        pass
        except OSError:
            pass
    return {key: str(value) for key, value in dirs.items()}


def allowed(path: Path, dbdir: Path):
    if str(path).startswith(("\\\\", "//")) or not path.is_absolute():
        raise ValueError("请选择本机上的普通文件夹。")
    if not path.is_dir():
        raise ValueError("目录不存在或无法访问，请重新选择。")
    if (
        getattr(path.lstat(), "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
        or path.is_symlink()
    ):
        raise ValueError("请直接选择原始目录，跳过链接和联接。")
    p = path.resolve(strict=True)
    protected = [dbdir.resolve(), ASSETS]
    if os.name == "nt":
        protected.extend(
            Path(os.environ[key]).resolve()
            for key in (
                "SystemRoot",
                "ProgramFiles",
                "ProgramFiles(x86)",
                "ProgramData",
                "LOCALAPPDATA",
                "APPDATA",
            )
            if os.environ.get(key)
        )
    else:
        protected += [
            Path("/" + key)
            for key in ("bin", "usr", "etc", "var/lib", "System", "Library", "Applications")
        ]
    if (
        p.parent == p
        or p == Path.home().resolve()
        or any(p.is_relative_to(base) for base in protected)
    ):
        raise ValueError("请选用独立的资料文件夹，跳过系统、程序目录和用户主目录。")
    if any(
        (p / marker).exists()
        for marker in (
            ".git",
            ".svn",
            "node_modules",
            "Cargo.toml",
            "package.json",
            "pyproject.toml",
            ".venv",
        )
    ):
        raise ValueError("检测到软件项目，为避免破坏文件引用，已跳过此目录。")
    return p


def candidate(path):
    if getattr(sys, "frozen", False) and path == Path(sys.executable):
        return False
    if path.name.startswith((".", "~", "$")) or path.suffix.lower() in {
        ".tmp",
        ".crdownload",
        ".partial",
        ".download",
        ".part",
        ".lnk",
        ".url",
        ".sys",
        ".dll",
        ".ini",
        ".db",
        ".lock",
        ".reg",
        ".bat",
        ".cmd",
        ".ps1",
    }:
        return False
    attrs = getattr(path.lstat(), "st_file_attributes", 0)
    return not attrs & (
        stat.FILE_ATTRIBUTE_HIDDEN
        | stat.FILE_ATTRIBUTE_SYSTEM
        | stat.FILE_ATTRIBUTE_OFFLINE
        | stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


class Service:
    def __init__(self, home=None):
        self.home = Path(home) if home else data_dir()
        self.home.mkdir(parents=True, exist_ok=True)
        self.store = Store(self.home / "history.sqlite3")
        self.settings_file = self.home / "preferences.json"
        self.prefs = dict(theme="system", model="", rename=True, rules=rules.INITIAL, pins=[])
        if self.settings_file.exists():
            try:
                self.prefs.update(
                    self._validate(json.loads(self.settings_file.read_text(encoding="utf-8")))
                )
            except (ValueError, TypeError, KeyError):
                pass
        self.folders = locations()
        self._lock = threading.RLock()
        self._scan = None
        self._pending = None
        self._drop = {}
        self._cancel = threading.Event()
        self.progress = {}
        self.working = False

    def _validate(self, p):
        if p["theme"] not in ("system", "light", "dark") or not isinstance(p["model"], str):
            raise ValueError("设置格式无效")
        return dict(
            theme=p["theme"],
            model=p["model"],
            rename=bool(p["rename"]),
            rules=[rules.validate_rule(r) for r in p["rules"]],
            pins=[s for s in p["pins"] if isinstance(s, str)][:12],
        )

    def _save(self, data):
        p = self._validate(data)
        temp = self.home / ("settings-" + uuid.uuid4().hex + ".tmp")
        temp.write_text(json.dumps(p, ensure_ascii=False, indent=2), encoding="utf-8")
        temp.replace(self.settings_file)
        self.prefs = p
        return p

    def dropped(self, path):
        token = uuid.uuid4().hex
        self._drop = {token: Path(path)}
        return token

    def _source(self, where, picker):
        if where == "sample":
            root = self.home / "示例文件" / uuid.uuid4().hex[:8]
            root.mkdir(parents=True, exist_ok=False)
            return shutil.copytree(ASSETS / "examples", root / "FileMind 示例")
        if where == "again" and self._scan:
            if self._scan["sample"]:
                return self._scan["root"]
            return allowed(self._scan["root"], self.home)
        if where == "picker":
            chosen = picker()
            return allowed(Path(chosen), self.home) if chosen else None
        if where in self._drop:
            return allowed(self._drop.pop(where), self.home)
        if where in self.folders:
            return allowed(Path(self.folders[where]), self.home)
        if where in self.prefs["pins"]:
            return allowed(Path(where), self.home)
        raise ValueError("请重新选择文件夹。")

    def _run(self, where, picker):
        self._pending = None
        self._cancel.clear()
        self.progress = {"done": 0, "total": 0, "file": ""}
        root = self._source(where, picker)
        if root is None:
            return None
        sample = where == "sample" or (where == "again" and self._scan["sample"])
        paths = []
        skipped = 0
        for path in root.iterdir():
            if self._cancel.is_set():
                return None
            try:
                if path.is_dir():
                    continue
                if not candidate(path):
                    skipped += 1
                    continue
                paths.append((path, snapshot(path)))
            except (ValueError, OSError):
                skipped += 1
        paths.sort(key=lambda pair: pair[0].name.casefold())
        prefs = self.prefs
        model = prefs["model"]
        available = model in analysis.models() if model else False
        mode = model if available else ""
        fallback = bool(model and not available)
        rows = []
        stamps = {}
        errors = 0
        categories = list(
            dict.fromkeys(
                rules.CATEGORIES
                + [r["folder"] for r in prefs["rules"] if r["enabled"] and "{" not in r["folder"]]
            )
        )
        for idx, (path, info) in enumerate(paths):
            if self._cancel.is_set():
                return None
            self.progress = {"done": idx, "total": len(paths), "file": path.name}
            try:
                if info != snapshot(path):
                    skipped += 1
                    continue
            except (ValueError, OSError):
                skipped += 1
                continue
            data = analysis.extract(path)
            stamp = info["mtime_ns"] / 1e9
            proposal = rules.propose(path, data["text"], stamp, prefs["rules"], prefs["rename"])
            if available and proposal["method"] != "rule":
                try:
                    if self._cancel.is_set():
                        return None
                    advice = analysis.suggest(path, data, model, categories)
                    if not prefs["rename"]:
                        advice["name"] = path.name
                    proposal = dict(**advice, method="ai", review=advice["folder"] == "其他")
                except ValueError as err:
                    errors += 1
                    proposal.update(reason=f"{err}。已使用本地规则", review=True)
                    if "未响应" in str(err) or "已安装" in str(err):
                        available = False
                        fallback = True
            stamps[path.name] = info
            rows.append(
                dict(
                    source=path.name, **proposal, size=info["size"], note=data["note"], stamp=stamp
                )
            )
        if self._cancel.is_set():
            return None
        self.progress = {"done": len(paths), "total": len(paths), "file": ""}
        for row, err in zip(rows, preview_errors(root, rows)):
            row["error"] = err
        token = uuid.uuid4().hex
        self._scan = dict(id=token, root=root, stamps=stamps, sample=sample)
        self._pending = None
        return dict(
            id=token,
            path=str(root),
            label=root.name,
            rows=rows,
            skipped=skipped,
            sample=sample,
            model=mode,
            fallback=fallback,
            errors=errors,
        )

    def _selected(self, data):
        if not self._scan or self._scan["id"] != data["id"]:
            raise ValueError("预览已失效，请重新扫描。")
        return self._scan

    def _plans(self, data):
        s = self._selected(data)
        result = []
        for item in data["rows"]:
            source = item["source"]
            if source not in s["stamps"]:
                raise ValueError("请重新扫描。")
            result.append(
                dict(
                    source=source,
                    name=item["name"],
                    folder=item["folder"],
                    snapshot=s["stamps"][source],
                )
            )
        return s["root"], result

    def dispatch(self, action, data=None, picker=None):
        data = data or {}
        if action == "progress":
            return self.progress
        if action == "cancel":
            self._cancel.set()
            return True
        if action == "models":
            return analysis.models()
        if action == "bootstrap":
            return dict(prefs=self.prefs, locations=self.folders, categories=rules.CATEGORIES)
        with self._lock:
            if action == "save":
                return self._save(dict(data, pins=self.prefs["pins"]))
            if action == "pin":
                path = picker()
                if not path:
                    return self.prefs
                path = str(allowed(Path(path), self.home))
                pins = self.prefs["pins"]
                if path in [*pins, *self.folders.values()]:
                    raise ValueError("该目录已在常用位置中。")
                if len(pins) >= 12:
                    raise ValueError("最多可添加 12 个常用位置。")
                return self._save(dict(self.prefs, pins=[*pins, path]))
            if action == "unpin":
                return self._save(
                    dict(self.prefs, pins=[p for p in self.prefs["pins"] if p != data["path"]])
                )
            if action == "scan":
                return self._run(data["where"], picker)
            if action == "inspect":
                s = self._selected(data)
                name = data["source"]
                if name not in s["stamps"] or s["stamps"][name] != snapshot(s["root"] / name):
                    raise ValueError("文件有变化，请重新扫描。")
                return analysis.extract(s["root"] / name)
            if action == "check":
                self._pending = None
                root, changes = self._plans(data)
                if not self._scan["sample"]:
                    allowed(root, self.home)
                if not changes:
                    raise ValueError("请先选择文件。")
                problems = preview_errors(root, changes)
                if any(problems):
                    return dict(errors=problems, token="")
                token = uuid.uuid4().hex
                self._pending = (token, root, changes)
                return dict(token=token, errors=[])
            if action == "history":
                return self.store.history()
            if action in ("apply", "undo"):
                self.working = True
                try:
                    if action == "undo":
                        result = self.store.undo(data["id"])
                    else:
                        if not self._pending or self._pending[0] != data["token"]:
                            raise ValueError("整理方案已失效，请重新确认。")
                        _, root, changes = self._pending
                        self._pending = None
                        if not self._scan["sample"]:
                            allowed(root, self.home)
                        result = self.store.apply(root, changes)
                    self._pending = None
                    return result
                finally:
                    self.working = False
            raise ValueError("未知操作。")
