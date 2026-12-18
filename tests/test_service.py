"""Exercise the same command boundary as the desktop view, entirely offline."""

import json
import os
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from backend import service


def rule(kind="content", match="报销", folder="票据", template="", enabled=True):
    return dict(kind=kind, match=match, folder=folder, template=template, enabled=enabled)


class ServiceTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name).resolve()
        self.state = base / "state"
        self.root = base / "资料"
        self.root.mkdir()
        # Windows TEMP is normally under protected LOCALAPPDATA. Redirect
        # protected locations into the fixture without relaxing allowed().
        self.enterContext(patch.dict(os.environ, {"LOCALAPPDATA": str(base / "appdata")}))
        self.enterContext(
            patch.object(
                service,
                "locations",
                return_value={"Downloads": str(self.root), "Desktop": str(base / "Desktop")},
            )
        )
        self.ollama = self.enterContext(
            patch.object(
                service.analysis, "_ollama", side_effect=AssertionError("Unexpected model request")
            )
        )
        self.app = service.Service(self.state)

    def file(self, name="未命名.txt", text="标题：办公用品报销\n文具及纸张"):
        path = self.root / name
        path.write_text(text, encoding="utf-8")
        return path

    def save(self, **settings):
        prefs = self.app.dispatch("bootstrap")["prefs"]
        return self.app.dispatch("save", prefs | settings)

    def scan(self, where="picker"):
        return self.app.dispatch("scan", {"where": where}, lambda: str(self.root))

    def test_old_date_and_running_executable(self):
        path = self.file()
        proposal = service.rules.propose(path, "一份旧资料", -1, [], True)
        self.assertEqual(proposal["name"], "一份旧资料.txt")
        with (
            patch.object(service.sys, "frozen", True, create=True),
            patch.object(service.sys, "executable", str(path)),
        ):
            self.assertFalse(service.candidate(path))

    def test_template_inspect_checked_plan_apply_and_restart_undo(self):
        original = self.file()
        when = datetime(2025, 3, 12, 12).timestamp()
        os.utime(original, (when, when))
        self.save(
            rules=[
                rule(enabled=False),
                rule(folder="财务\\{年月}", template="{日期}_{标题}_{原名}"),
                rule(kind="extension", match=".txt", folder="次选"),
            ]
        )
        plan = self.scan()
        (row,) = plan["rows"]
        self.assertEqual(
            (row["method"], row["folder"], row["name"], row["error"]),
            ("rule", "财务/2025-03", "2025-03-12_办公用品报销_未命名.txt", ""),
        )
        self.assertNotIn("snapshot", row)
        self.assertNotIn("text", row)
        inspected = self.app.dispatch("inspect", dict(id=plan["id"], source=original.name))
        self.assertIn("文具及纸张", inspected["text"])
        checked = self.app.dispatch("check", plan)
        self.assertTrue(checked["token"])
        self.assertEqual(checked["errors"], [])
        self.assertEqual(list(self.root.iterdir()), [original])
        self.assertEqual(self.app.dispatch("history"), [])
        expected = self.root / row["folder"] / row["name"]
        row.update(folder="未经确认", name="篡改.txt")
        with self.assertRaises(ValueError):
            self.app.dispatch("apply", {"token": "invalid"})
        result = self.app.dispatch("apply", checked | {"rows": [row]})
        self.assertEqual((result["done"], result["failed"]), (1, []))
        self.assertTrue(expected.is_file())
        self.assertFalse(original.exists())
        with self.assertRaises(ValueError):
            self.app.dispatch("apply", checked)
        restarted = service.Service(self.state)
        (batch,) = restarted.dispatch("history")
        self.assertEqual(batch["id"], result["id"])
        self.assertEqual(restarted.dispatch("undo", batch)["done"], 1)
        self.assertEqual(list(self.root.iterdir()), [original])
        self.assertIn("文具及纸张", original.read_text(encoding="utf-8"))
        self.assertEqual(restarted.dispatch("history")[0]["remaining"], 0)
        self.ollama.assert_not_called()

    def test_scan_top_level_only_ignored_names_and_unknown_type(self):
        self.file("2.ZIP", "")
        self.file("1.unknown", "")
        ignored = [
            ".env",
            "~$draft.docx",
            "$tmp",
            "bad.crdownload",
            "old.Part",
            "a.lnk",
            "readme.url",
            "secret.db",
            "a.ps1",
            "b.tmp",
            "boot.ini",
        ]
        for name in ignored:
            self.file(name)
        (self.root / "sub").mkdir()
        self.file("sub/other.txt")
        result = self.scan("Downloads")
        self.assertEqual(result["skipped"], len(ignored))
        unknown, archive = result["rows"]
        self.assertEqual(
            (unknown["source"], unknown["folder"], unknown["review"]), ("1.unknown", "其他", True)
        )
        self.assertEqual(
            (archive["source"], archive["folder"], archive["method"]), ("2.ZIP", "压缩包", "rule")
        )

    def test_invalid_sources_protected_folders_and_drop_ticket(self):
        self.assertIsNone(self.app.dispatch("scan", {"where": "picker"}, lambda: None))
        ticket = self.app.dropped(str(self.root))
        self.assertEqual(self.scan(ticket)["rows"], [])
        for location in (ticket, str(self.root), "Desktop", "missing"):
            with self.subTest(location=location), self.assertRaises(ValueError):
                self.scan(location)
        for marker in (".git", "package.json", "pyproject.toml"):
            path = self.file(marker, "")
            with self.subTest(marker=marker), self.assertRaises(ValueError):
                self.scan()
            path.unlink()
        for protected in (self.state, self.state / "sub", Path(os.environ["LOCALAPPDATA"])):
            protected.mkdir(exist_ok=True)
            with self.assertRaises(ValueError):
                self.app.dispatch("scan", {"where": "picker"}, lambda: str(protected))

    def test_foreign_file_and_expired_scan_id_or_confirmation(self):
        self.file()
        plan = self.scan()
        self.file("new.txt")
        with self.assertRaises(ValueError):
            self.app.dispatch("inspect", dict(id=plan["id"], source="new.txt"))
        with self.assertRaises(ValueError):
            self.app.dispatch("check", dict(id=plan["id"], rows=[dict(source="new.txt")]))
        with self.assertRaises(ValueError):
            self.app.dispatch("check", dict(id=plan["id"], rows=[]))
        checked = self.app.dispatch("check", plan)
        self.scan("again")
        with self.assertRaises(ValueError):
            self.app.dispatch("check", plan)
        with self.assertRaises(ValueError):
            self.app.dispatch("apply", checked)

    def test_recheck_project_protection_before_check_and_apply(self):
        original = self.file()
        plan = self.scan()
        marker = self.file("package.json", "{}")
        with self.assertRaises(ValueError):
            self.app.dispatch("check", plan)
        marker.unlink()
        checked = self.app.dispatch("check", plan)
        self.file("package.json", "{}")
        with self.assertRaises(ValueError):
            self.app.dispatch("apply", checked)
        marker.unlink()
        with self.assertRaises(ValueError):
            self.app.dispatch("apply", checked)
        self.assertTrue(original.is_file())
        self.assertFalse(self.app.working)
        self.assertEqual(self.app.dispatch("history"), [])

    def test_failed_scan_or_check_also_invalidates_old_confirmation(self):
        original = self.file()
        plan = self.scan()
        checked = self.app.dispatch("check", plan)
        with self.assertRaises(ValueError):
            self.app.dispatch("check", plan | {"id": "stale"})
        with self.assertRaises(ValueError):
            self.app.dispatch("apply", checked)
        checked = self.app.dispatch("check", plan)
        marker = self.file("package.json", "{}")
        with self.assertRaises(ValueError):
            self.scan("again")
        marker.unlink()
        with self.assertRaises(ValueError):
            self.app.dispatch("apply", checked)
        self.assertTrue(original.is_file())

    def test_existing_conflicts_duplicate_names_and_manual_correction(self):
        first = self.file("a.txt")
        second = self.file("b.txt")
        (self.root / "财务").mkdir()
        occupied = self.file("财务/a.txt", "保留")
        plan = self.scan()
        a, b = plan["rows"]
        self.assertTrue(a["error"])
        self.assertFalse(self.app.dispatch("check", plan)["token"])
        a.update(name="同名.txt")
        b.update(name="同名.txt")
        errors = self.app.dispatch("check", plan)
        self.assertFalse(errors["token"])
        self.assertTrue(all(errors["errors"]))
        a.update(folder="../越界")
        self.assertFalse(self.app.dispatch("check", plan)["token"])
        a.update(folder="财务", name="改名.txt")
        checked = self.app.dispatch("check", plan | dict(rows=[a]))
        self.assertEqual(self.app.dispatch("apply", checked)["done"], 1)
        self.assertFalse(first.exists())
        self.assertTrue(second.exists())
        self.assertTrue((self.root / "财务/改名.txt").exists())
        self.assertEqual(occupied.read_text(encoding="utf-8"), "保留")

    def test_change_or_conflict_after_confirmation(self):
        original = self.file("a.txt")
        self.file("b.txt")
        plan = self.scan()
        checked = self.app.dispatch("check", plan)
        original.write_text("已在外部编辑", encoding="utf-8")
        with self.assertRaises(ValueError):
            self.app.dispatch("inspect", dict(id=plan["id"], source="a.txt"))
        (self.root / "财务").mkdir()
        occupied = self.file("财务/b.txt", "保留")
        result = self.app.dispatch("apply", checked)
        self.assertEqual((result["done"], len(result["failed"])), (0, 2))
        self.assertEqual(occupied.read_text(encoding="utf-8"), "保留")
        self.assertEqual(original.read_text(encoding="utf-8"), "已在外部编辑")
        self.assertTrue((self.root / "b.txt").exists())
        self.assertFalse(self.app.working)

    def test_settings_pins_rename_opt_out_and_invalid_rules(self):
        extra = self.root.parent / "收藏"
        extra.mkdir()
        self.app.dispatch("pin", picker=lambda: str(extra))
        with self.assertRaises(ValueError):
            self.app.dispatch("pin", picker=lambda: str(extra))
        self.file("未命名.txt")
        expected = self.save(
            theme="dark",
            rename=False,
            pins=["伪造位置"],
            rules=[rule(template="改名", folder="归档")],
        )
        self.assertEqual(expected["pins"], [str(extra)])
        for bad in [
            rule(folder="../../异常"),
            rule(folder="C:\\Windows"),
            rule(template="a/b"),
            rule(template="{未知}"),
            rule(match="，,"),
        ]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.save(rules=[bad])
        with self.assertRaises(ValueError):
            self.save(theme="unknown")
        self.app = service.Service(self.state)
        self.assertEqual(self.app.dispatch("bootstrap")["prefs"], expected)
        self.assertEqual(self.scan(str(extra))["rows"], [])
        self.app.dispatch("unpin", {"path": str(extra)})
        with self.assertRaises(ValueError):
            self.scan(str(extra))
        (row,) = self.scan()["rows"]
        self.assertEqual((row["name"], row["folder"]), ("未命名.txt", "归档"))

    def test_scan_cancel_and_restart(self):
        original = self.file()
        extract = service.analysis.extract

        def cancel(path):
            self.assertEqual(self.app.dispatch("progress")["file"], original.name)
            self.app.dispatch("cancel")
            return extract(path)

        with patch.object(service.analysis, "extract", side_effect=cancel):
            self.assertIsNone(self.scan())
        self.assertEqual(len(self.scan()["rows"]), 1)
        self.assertEqual(self.app.dispatch("progress"), dict(done=1, total=1, file=""))
        self.assertTrue(original.is_file())

    def test_missing_model_falls_back_to_local_text(self):
        self.file()
        self.save(model="missing:latest")
        self.ollama.side_effect = None
        self.ollama.return_value = {"models": []}
        scan = self.scan()
        self.assertTrue(scan["fallback"])
        self.assertEqual(scan["model"], "")
        (row,) = scan["rows"]
        self.assertEqual(
            (row["method"], row["folder"], row["name"]), ("local", "财务", "办公用品报销.txt")
        )
        self.ollama.assert_called_once_with("/api/tags")

    def test_ollama_integration_custom_rules_win_and_invalid_advice_is_rejected(self):
        self.file("a.txt")
        self.file("b.txt")
        self.file("发票.txt")
        self.save(model="local:latest")
        submitted = []

        def offline(route, payload=None, timeout=None):
            if route == "/api/tags":
                return {"models": [{"name": "local:latest"}]}
            if route == "/api/show":
                return {"capabilities": ["completion"]}
            self.assertEqual(route, "/api/chat")
            sample = json.loads(payload["messages"][-1]["content"])
            submitted.append(sample["文件名"])
            folder = "工作" if sample["文件名"] == "a.txt" else "../异常"
            advice = dict(folder=folder, name="文具清单.txt", reason="正文含有文具")
            return {"message": {"content": json.dumps(advice)}}

        self.ollama.side_effect = offline
        scan = self.scan()
        self.assertEqual(submitted, ["a.txt", "b.txt"])
        a, b, invoice = scan["rows"]
        self.assertEqual((a["method"], a["folder"], a["name"]), ("ai", "工作", "文具清单.txt"))
        self.assertEqual((b["method"], b["folder"], b["review"]), ("local", "财务", True))
        self.assertEqual((invoice["method"], invoice["folder"]), ("rule", "财务"))
        self.assertEqual(scan["errors"], 1)
        self.save(rename=False)
        self.assertEqual(self.scan()["rows"][0]["name"], "a.txt")


if __name__ == "__main__":
    unittest.main()
