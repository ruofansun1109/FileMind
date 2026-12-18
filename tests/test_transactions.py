import json
import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from backend import transactions as tx


class TransactionTests(unittest.TestCase):
    def setUp(self):
        sandbox = tempfile.TemporaryDirectory()
        self.addCleanup(sandbox.cleanup)
        self.root = Path(sandbox.name) / "Downloads"
        self.root.mkdir()
        self.db = Path(sandbox.name) / "state.sqlite"
        self.store = tx.Store(self.db)
        self.a = self.root / "1.pdf"
        self.b = self.root / "2.pdf"
        self.a.write_bytes(b"first")
        self.b.write_bytes(b"second")

    def change(self, src=None, folder="财务/03月", name="办公.pdf"):
        file = src or self.a
        return dict(
            source=file.name,
            folder=folder,
            name=name,
            snapshot=json.loads(json.dumps(tx.snapshot(file))),
        )

    def test_preview_readonly_apply_reopen_and_undo(self):
        changes = [self.change(), self.change(self.b, "", "产品.pdf")]
        self.assertEqual(tx.preview_errors(self.root, changes), ["", ""])
        self.assertEqual(
            tx.preview_errors(self.root, [dict(source="1.pdf", folder="工作", name="a.pdf")]), [""]
        )
        self.assertEqual(set(self.root.iterdir()), {self.a, self.b})
        self.assertEqual(self.store.history(), [])
        result = self.store.apply(self.root, changes)
        self.assertEqual((result["done"], result["failed"]), (2, []))
        self.assertFalse(self.a.exists())
        self.assertEqual((self.root / "财务/03月/办公.pdf").read_bytes(), b"first")
        self.assertEqual((self.root / "产品.pdf").read_bytes(), b"second")
        store = tx.Store(self.db)
        (batch,) = store.history()
        self.assertEqual(batch["id"], result["id"])
        self.assertEqual(batch["root"], str(self.root))
        self.assertEqual(batch["count"], 2)
        self.assertEqual(batch["remaining"], 2)
        self.assertEqual(
            batch["items"][0], dict(source="1.pdf", target="财务/03月/办公.pdf", undone=False)
        )
        self.assertEqual(store.undo(batch["id"])["done"], 2)
        self.assertEqual(store.undo(batch["id"])["done"], 0)
        self.assertEqual(set(self.root.iterdir()), {self.a, self.b})
        self.assertEqual(self.a.read_bytes(), b"first")
        self.assertEqual(self.b.read_bytes(), b"second")
        self.assertEqual(store.history()[0]["remaining"], 0)

    def test_illegal_targets_and_sources(self):
        for override in [
            dict(name=".."),
            dict(name="C:foo.pdf"),
            dict(name="office.exe"),
            dict(name="NUL.pdf"),
            dict(name="1.pdf:stream.pdf"),
            dict(name="x/y.pdf"),
            dict(folder=".."),
            dict(folder="../outside"),
            dict(folder="..\\outside"),
            dict(folder="/outside"),
            dict(folder="C:\\Windows"),
            dict(folder="aux"),
            dict(folder="a//b"),
            dict(folder="a/b."),
            dict(folder=" . "),
            dict(source="../1.pdf"),
            dict(source="folder/1.pdf"),
            dict(name="1.pdf", folder=""),
            dict(snapshot=None),
        ]:
            with self.subTest(override=override):
                result = self.store.apply(self.root, [self.change() | override])
                self.assertEqual(result["done"], 0)
                self.assertTrue(result["failed"][0]["error"])
        self.assertEqual(set(self.root.iterdir()), {self.a, self.b})
        self.assertEqual(self.store.history(), [])

    def test_duplicate_names_and_reserved_subpaths(self):
        for changes in [
            [self.change(), self.change(self.b, name="办公.PDF")],
            [self.change(), self.change(name="另一份.pdf")],
            [self.change(folder="工作"), self.change(self.b, folder="工作/办公.pdf")],
        ]:
            self.assertTrue(all(tx.preview_errors(self.root, changes)))
            self.assertEqual(len(self.store.apply(self.root, changes)["failed"]), 2)
        self.assertEqual(set(self.root.iterdir()), {self.a, self.b})

    def test_replaced_with_matching_size_and_timestamp(self):
        pending = self.change()
        old = self.a.rename(self.root / "old.pdf")
        self.a.write_bytes(b"first")
        os.utime(self.a, ns=(old.stat().st_atime_ns, old.stat().st_mtime_ns))
        self.assertEqual(self.store.apply(self.root, [pending])["done"], 0)
        self.assertEqual(self.a.read_bytes(), b"first")

    def test_parallel_apply_same_target(self):
        pending = [self.change(), self.change(self.b)]
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda c: tx.Store(self.db).apply(self.root, [c]), pending))
        self.assertEqual(sum(r["done"] for r in results), 1)
        self.assertEqual(sum(len(r["failed"]) for r in results), 1)
        (batch,) = self.store.history()
        self.assertEqual(self.store.undo(batch["id"])["done"], 1)
        self.assertEqual(set(self.root.iterdir()), {self.a, self.b})

    def test_changed_before_apply_and_occupied_source_on_undo(self):
        changes = [self.change(), self.change(self.b, name="另一份.pdf")]
        self.b.write_bytes(b"changed")
        result = self.store.apply(self.root, changes)
        self.assertEqual(result["done"], 1)
        self.assertEqual(result["failed"][0]["source"], "2.pdf")
        self.a.write_bytes(b"new file")
        self.assertEqual(self.store.undo(result["id"])["done"], 0)
        self.assertEqual(self.a.read_bytes(), b"new file")
        self.a.unlink()
        self.assertEqual(self.store.undo(result["id"])["done"], 1)
        self.assertEqual(self.a.read_bytes(), b"first")

    def test_modified_file_not_undone_and_history_order(self):
        first = self.store.apply(self.root, [self.change()])
        second = self.store.apply(self.root, [self.change(self.b, name="其他.pdf")])
        self.assertEqual([r["id"] for r in self.store.history()], [second["id"], first["id"]])
        target = self.root / "财务/03月/办公.pdf"
        target.write_bytes(b"edited")
        self.assertTrue(self.store.undo(first["id"])["failed"])
        self.assertEqual(self.store.undo(second["id"])["done"], 1)
        self.assertEqual(target.read_bytes(), b"edited")
        self.assertFalse(self.a.exists())

    def test_preexisting_folders_and_unrelated_files_survive(self):
        parent = self.root / "财务"
        parent.mkdir()
        result = self.store.apply(self.root, [self.change()])
        extra = parent / "03月/notes.txt"
        extra.write_bytes(b"other")
        self.assertEqual(self.store.undo(result["id"])["done"], 1)
        self.assertEqual(extra.read_bytes(), b"other")
        result = self.store.apply(self.root, [self.change(folder="财务")])
        extra.unlink()
        extra.parent.rmdir()
        self.store.undo(result["id"])
        self.assertTrue(parent.is_dir())

    def test_existing_file_and_late_collision_never_overwritten(self):
        target = self.root / "new.pdf"
        change = self.change(folder="", name="new.pdf")
        target.write_bytes(b"other")
        self.assertTrue(tx.preview_errors(self.root, [change])[0])
        self.assertEqual(self.store.apply(self.root, [change])["done"], 0)
        target.unlink()
        rename = tx._move

        def race(src, dst):
            dst.write_bytes(b"other")
            rename(src, dst)

        with patch.object(tx, "_move", side_effect=race):
            self.assertEqual(self.store.apply(self.root, [change])["done"], 0)
        self.assertEqual(target.read_bytes(), b"other")
        self.assertEqual(self.a.read_bytes(), b"first")

    def test_link_rejected_in_destination_and_undo(self):
        outside = self.root.parent / "Other"
        outside.mkdir()
        link = self.root / "link"
        if os.name == "nt":
            import _winapi

            _winapi.CreateJunction(str(outside), str(link))
        else:
            link.symlink_to(outside, target_is_directory=True)
        self.assertEqual(
            self.store.apply(self.root, [self.change(folder="link/folder")])["done"], 0
        )
        self.assertFalse(list(outside.iterdir()))
        with self.assertRaises(ValueError):
            tx.snapshot(link)
        result = self.store.apply(self.root, [self.change(folder="real")])
        (self.root / "real").rename(outside / "real")
        if os.name == "nt":
            _winapi.CreateJunction(str(outside / "real"), str(self.root / "real"))
        else:
            (self.root / "real").symlink_to(outside / "real", target_is_directory=True)
        self.assertEqual(self.store.undo(result["id"])["done"], 0)
        self.assertEqual((outside / "real/办公.pdf").read_bytes(), b"first")

    def test_recover_interrupted_moves_in_both_directions(self):
        rename = tx._move

        def power_loss(src, dst):
            rename(src, dst)
            raise SystemExit()

        with patch.object(tx, "_move", side_effect=power_loss), self.assertRaises(SystemExit):
            self.store.apply(self.root, [self.change(), self.change(self.b, name="其他.pdf")])
        self.assertEqual(self.b.read_bytes(), b"second")
        store = tx.Store(self.db)
        (batch,) = store.history()
        self.assertEqual((batch["count"], batch["remaining"]), (1, 1))
        with patch.object(tx, "_move", side_effect=power_loss), self.assertRaises(SystemExit):
            store.undo(batch["id"])
        self.assertEqual(tx.Store(self.db).history()[0]["remaining"], 0)
        self.assertEqual(self.a.read_bytes(), b"first")

    def test_recover_interrupted_move_before_external_edit(self):
        rename = tx._move

        def power_loss(src, dst):
            rename(src, dst)
            raise SystemExit()

        with patch.object(tx, "_move", side_effect=power_loss), self.assertRaises(SystemExit):
            self.store.apply(self.root, [self.change()])
        target = self.root / "财务/03月/办公.pdf"
        target.write_bytes(b"changed")
        store = tx.Store(self.db)
        (batch,) = store.history()
        self.assertEqual(store.undo(batch["id"])["done"], 0)
        self.assertEqual(target.read_bytes(), b"changed")


if __name__ == "__main__":
    unittest.main()
