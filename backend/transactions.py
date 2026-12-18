"""Review and apply local moves, with a durable per-file undo journal.

The client supplies only relative file names. The scanner's original snapshots
must stay in Python because JavaScript numbers cannot represent nanoseconds.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import stat
import time
import unicodedata
import uuid
from collections import Counter
from contextlib import closing, contextmanager
from pathlib import Path


def _plain(path: Path, directory=False) -> os.stat_result:
    info = path.lstat()
    if stat.S_ISLNK(info.st_mode) or (
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    ):
        raise ValueError("已跳过符号链接、目录联接或其他重解析点")
    if directory and not stat.S_ISDIR(info.st_mode):
        raise ValueError("目录路径已被文件占用")
    if not directory and not stat.S_ISREG(info.st_mode):
        raise ValueError("只能整理普通文件")
    return info


def snapshot(path: Path) -> dict:
    """Capture file identity and modification metadata without reading content."""
    info = _plain(Path(path))
    return dict(size=info.st_size, mtime_ns=info.st_mtime_ns, dev=info.st_dev, ino=info.st_ino)


def _directory_id(path: Path) -> str:
    info = _plain(path, directory=True)
    return f"{info.st_dev}:{info.st_ino}"


def _root(path: Path) -> Path:
    path = Path(path)
    _directory_id(path)
    return path.resolve(strict=True)


def _component(value: str) -> str:
    if (
        not isinstance(value, str)
        or not value.strip()
        or value.endswith((" ", "."))
        or re.search(r'[\x00-\x1f\u202a-\u202e\u2066-\u2069<>:"/\\|?*]', value)
        or len(value.encode("utf-16-le")) > 510
        or re.fullmatch(
            r"CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[0-9¹²³]",
            value.split(".")[0].rstrip(),
            re.IGNORECASE,
        )
    ):
        raise ValueError("文件名或目录名无效，请检查保留名称、特殊字符和路径")
    return value


def _target(change: dict) -> str:
    source = _component(change.get("source"))
    name = _component(change.get("name"))
    if Path(source).suffix.casefold() != Path(name).suffix.casefold():
        raise ValueError("请保留原文件的扩展名")
    folder = change.get("folder", "")
    if not isinstance(folder, str):
        raise ValueError("目标目录无效")
    parts = [_component(p) for p in folder.replace("\\", "/").split("/")] if folder else []
    if not parts and _key(source) == _key(name):
        raise ValueError("文件名和目录均未改变")
    return "/".join([*parts, name])


def _key(value: str) -> str:
    return unicodedata.normalize("NFC", value).casefold()


def _free(path: Path):
    try:
        path.lstat()
    except FileNotFoundError:
        return
    raise FileExistsError("文件名已被占用")


def _reason(exc: Exception) -> str:
    if isinstance(exc, FileExistsError):
        return "已有同名文件或目录，已跳过以避免覆盖"
    if isinstance(exc, FileNotFoundError):
        return "文件或目录已不存在，请重新扫描"
    if isinstance(exc, PermissionError):
        return "文件正在使用或无权访问"
    if isinstance(exc, OSError):
        return f"无法操作文件（{exc.strerror or exc.errno}）"
    return str(exc)


def _folder(root: Path, relative: str, created=None) -> Path:
    """Check each ancestor, including junctions. Only apply may create folders."""
    parent = root
    parts = [_component(part) for part in relative.split("/")]
    for part in parts[:-1]:
        parent = parent / part
        try:
            _directory_id(parent)
        except FileNotFoundError:
            if created is None:
                break
            parent.mkdir()
            created(parent, _directory_id(parent))
    return root.joinpath(*parts)


def _check_source(path: Path, expected: dict):
    if snapshot(path) != expected:
        raise ValueError("文件已被修改或替换，已保留现状")


def preview_errors(root: Path, changes: list[dict]) -> list[str]:
    """Return parallel per-row errors, without creating any folders or files."""
    try:
        root = _root(root)
    except (ValueError, OSError) as exc:
        return [_reason(exc)] * len(changes)
    targets = [""] * len(changes)
    errors = [""] * len(changes)
    sources, names, parents = Counter(), Counter(), set()
    for i, change in enumerate(changes):
        try:
            target = targets[i] = _target(change)
            sources[_key(change["source"])] += 1
            names[_key(target)] += 1
            parts = _key(target).split("/")
            parents.update("/".join(parts[:j]) for j in range(1, len(parts)))
        except ValueError as exc:
            errors[i] = _reason(exc)
    for i, (change, target) in enumerate(zip(changes, targets)):
        if not target:
            continue
        try:
            if sources[_key(change["source"])] > 1:
                raise ValueError("同一文件在方案中出现了多次")
            key = _key(target)
            parts = key.split("/")
            if (
                names[key] > 1
                or key in parents
                or any("/".join(parts[:j]) in names for j in range(1, len(parts)))
            ):
                raise ValueError("本批次有多个项目使用相同的目标路径")
            source = root / change["source"]
            if "snapshot" in change:
                _check_source(source, change["snapshot"])
            else:
                snapshot(source)
            _free(_folder(root, target))
        except (ValueError, OSError) as exc:
            errors[i] = _reason(exc)
    return errors


def _move(source: Path, destination: Path):
    """No replace, including when a third party wins the final name race."""
    if os.name == "nt":
        # On Windows os.rename fails if the destination already exists.
        os.rename(source, destination)
    else:
        # POSIX rename silently replaces a file. Require same-volume hard links
        # instead. An interruption may leave two links, never zero.
        os.link(source, destination, follow_symlinks=False)
        if not source.samefile(destination):
            raise ValueError("文件在整理期间发生变化，请检查原目录")
        source.unlink()


_SCHEMA = """
CREATE TABLE IF NOT EXISTS fm_batches (
    id TEXT PRIMARY KEY, root TEXT NOT NULL, root_id TEXT NOT NULL, created REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS fm_moves (
    batch TEXT NOT NULL, source TEXT NOT NULL, target TEXT NOT NULL,
    stamp TEXT NOT NULL, state TEXT NOT NULL, PRIMARY KEY (batch,source)
);
CREATE TABLE IF NOT EXISTS fm_folders (
    batch TEXT NOT NULL, path TEXT NOT NULL, identity TEXT NOT NULL, PRIMARY KEY (batch,path)
);
"""


def _batch_root(batch: sqlite3.Row) -> Path:
    root = _root(Path(batch["root"]))
    if _directory_id(root) != batch["root_id"]:
        raise ValueError("原目录已被替换，操作已停止")
    return root


def _record_paths(root: Path, record: sqlite3.Row) -> tuple[Path, Path]:
    # Revalidate even when reading historical entries from the local database.
    folder, _, name = record["target"].rpartition("/")
    relative = _target(dict(source=record["source"], folder=folder, name=name))
    if relative != record["target"]:
        raise ValueError("历史路径无效")
    return root / record["source"], _folder(root, relative)


def _recover(db: sqlite3.Connection):
    """Reconcile interrupted operations using identity, without moving files."""
    rows = db.execute("""
        SELECT b.*,m.source,m.target,m.stamp,m.state FROM fm_moves m
        JOIN fm_batches b ON b.id=m.batch WHERE state IN ('moving','undoing')
    """).fetchall()
    for row in rows:
        try:
            root = _batch_root(row)
            src, dst = _record_paths(root, row)
            stamp = json.loads(row["stamp"])
            # A file edited between a crash and restart still belongs in
            # history. Undo will independently check its size and timestamp.
            expected = (stamp["dev"], stamp["ino"])
            try:
                current = snapshot(src)
                at_source = (current["dev"], current["ino"]) == expected
            except FileNotFoundError:
                at_source = False
            if not at_source:
                current = snapshot(dst)
                if (current["dev"], current["ino"]) != expected:
                    continue
            if at_source and row["state"] == "moving":
                db.execute(
                    "DELETE FROM fm_moves WHERE batch=? AND source=?", (row["id"], row["source"])
                )
            else:
                db.execute(
                    "UPDATE fm_moves SET state=? WHERE batch=? AND source=?",
                    ("undone" if at_source else "done", row["id"], row["source"]),
                )
        except (ValueError, OSError):
            # A disconnected disk or ambiguous identity must not cause a move.
            continue


def _cleanup(db: sqlite3.Connection, batch: str, root: Path):
    saved = db.execute("SELECT * FROM fm_batches WHERE id=?", (batch,)).fetchone()
    try:
        if _batch_root(saved) != root:
            return
    except (ValueError, OSError):
        return
    rows = db.execute(
        "SELECT * FROM fm_folders WHERE batch=? ORDER BY length(path) DESC", (batch,)
    ).fetchall()
    for row in rows:
        try:
            path = _folder(root, row["path"] + "/_").parent
            if _directory_id(path) == row["identity"]:
                path.rmdir()  # Never recursive. Existing contents always win.
        except (ValueError, OSError):
            pass
    db.execute("DELETE FROM fm_folders WHERE batch=?", (batch,))


class Store:
    def __init__(self, db_path: Path):
        self.path = Path(db_path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connection(init=True):
            pass

    @contextmanager
    def _connection(self, init=False):
        # Serialize writers across processes, including the gap between committing
        # intent and committing results. The OS releases the lock on process exit.
        with closing(sqlite3.connect(str(self.path) + ".lock", timeout=30)) as lock:
            lock.execute("BEGIN EXCLUSIVE")
            with closing(sqlite3.connect(self.path, timeout=30)) as db:
                db.row_factory = sqlite3.Row
                if init:
                    db.executescript(_SCHEMA)
                with db:
                    _recover(db)
                yield db

    def apply(self, root: Path, changes: list[dict]) -> dict:
        result = dict(id="", done=0, failed=[])
        with self._connection() as db:
            try:
                root = _root(root)
                identity = _directory_id(root)
            except (ValueError, OSError) as exc:
                result["failed"] = [
                    dict(source=c.get("source", ""), error=_reason(exc)) for c in changes
                ]
                return result
            jobs = []
            for change, error in zip(changes, preview_errors(root, changes)):
                if not error and "snapshot" not in change:
                    error = "缺少扫描记录，请重新扫描"
                if error:
                    result["failed"].append(dict(source=change.get("source", ""), error=error))
                else:
                    jobs.append((change["source"], _target(change), change["snapshot"]))
            if not jobs:
                return result
            batch = uuid.uuid4().hex
            with db:
                db.execute(
                    "INSERT INTO fm_batches VALUES (?,?,?,?)",
                    (batch, str(root), identity, time.time()),
                )
                db.executemany(
                    "INSERT INTO fm_moves VALUES (?,?,?,?,'moving')",
                    [(batch, src, dst, json.dumps(stamp)) for src, dst, stamp in jobs],
                )

            def remember(folder, folder_id):
                db.execute(
                    "INSERT INTO fm_folders VALUES (?,?,?)",
                    (batch, folder.relative_to(root).as_posix(), folder_id),
                )

            with db:
                for source, target, stamp in jobs:
                    try:
                        if _directory_id(root) != identity:
                            raise ValueError("原目录已被替换，操作已停止")
                        dst = _folder(root, target, remember)
                        _free(dst)
                        _check_source(root / source, stamp)
                        _move(root / source, dst)
                    except (ValueError, OSError) as exc:
                        result["failed"].append(dict(source=source, error=_reason(exc)))
                        db.execute(
                            "DELETE FROM fm_moves WHERE batch=? AND source=?", (batch, source)
                        )
                    else:
                        db.execute(
                            "UPDATE fm_moves SET state='done' WHERE batch=? AND source=?",
                            (batch, source),
                        )
                        result["done"] += 1
                        result["id"] = batch
                if not result["done"]:
                    _cleanup(db, batch, root)
                    db.execute("DELETE FROM fm_batches WHERE id=?", (batch,))
        return result

    def undo(self, batch_id: str) -> dict:
        result = dict(id=batch_id, done=0, failed=[])
        with self._connection() as db:
            batch = db.execute("SELECT * FROM fm_batches WHERE id=?", (batch_id,)).fetchone()
            if not batch:
                raise ValueError("未找到这条整理记录")
            rows = db.execute(
                "SELECT * FROM fm_moves WHERE batch=? AND state IN ('done','undoing') ORDER BY rowid DESC",
                (batch_id,),
            ).fetchall()
            if not rows:
                return result
            with db:
                db.execute(
                    "UPDATE fm_moves SET state='undoing' WHERE batch=? AND state='done'",
                    (batch_id,),
                )
            with db:
                for row in rows:
                    try:
                        root = _batch_root(batch)
                        original, current = _record_paths(root, row)
                        _free(original)
                        _check_source(current, json.loads(row["stamp"]))
                        _move(current, original)
                    except (ValueError, OSError) as exc:
                        result["failed"].append(dict(source=row["source"], error=_reason(exc)))
                        state = "done"
                    else:
                        result["done"] += 1
                        state = "undone"
                    db.execute(
                        "UPDATE fm_moves SET state=? WHERE batch=? AND source=?",
                        (state, batch_id, row["source"]),
                    )
                if not result["failed"]:
                    _cleanup(db, batch_id, root)
        return result

    def history(self) -> list[dict]:
        with self._connection() as db:
            rows = db.execute("""
                SELECT b.id,b.root,b.created,m.source,m.target,m.state FROM fm_batches b
                JOIN fm_moves m ON m.batch=b.id WHERE m.state IN ('done','undone','undoing')
                ORDER BY b.rowid DESC,m.rowid
            """)
            result = {}
            for row in rows:
                batch = result.setdefault(
                    row["id"],
                    dict(
                        id=row["id"],
                        root=row["root"],
                        created=row["created"],
                        count=0,
                        remaining=0,
                        items=[],
                    ),
                )
                undone = row["state"] == "undone"
                batch["count"] += 1
                batch["remaining"] += int(not undone)
                batch["items"].append(
                    dict(source=row["source"], target=row["target"], undone=undone)
                )
            return list(result.values())
