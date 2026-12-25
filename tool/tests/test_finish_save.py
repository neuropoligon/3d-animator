"""Saving an improved piece back to its model's folder (web/finish_save.py). Run with the SF3D interpreter; a temporary
folder, the Recycle Bin replaced by a list."""
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

TOOL = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(TOOL / "web"), str(TOOL)]
import finish_save as S


class SaveTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.work = self.root / "work"
        self.binned = {}

        def to_bin(paths):
            for p in paths:
                self.binned[p.name] = p.read_bytes() if p.is_file() else None
                p.unlink() if p.is_file() else shutil.rmtree(p)
        bin_ = patch.object(S.RM, "to_bin", side_effect=to_bin)
        bin_.start()
        self.addCleanup(bin_.stop)

    def model(self, *where, data=b"tripo"):
        p = self.root.joinpath(*where)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        return p

    def run_of(self, src, name, data, parent=None):
        d = self.work / name
        d.mkdir(parents=True)
        if not parent:
            shutil.copyfile(src, d / "source.glb")
        (d / "result.glb").write_bytes(data)
        S.note(d, None if parent else src, parent)
        return d

    def test_beside_never_overwrites(self):
        src = self.model("set", "cuirass.glb")
        taken = self.model("set", "cuirass_improved.glb", data=b"mine")
        a = self.run_of(src, "a", b"better")
        first = S.save(a, "beside")
        self.assertEqual(first.name, "cuirass_improved_2.glb")
        self.assertEqual(S.save(a, "beside"), first)   # (pressed twice)
        self.assertEqual((taken.read_bytes(), src.read_bytes(), first.read_bytes()), (b"mine", b"tripo", b"better"))
        again = self.run_of(first, "b", b"best")   # (an improved one improved: no «_improved_improved»)
        self.assertEqual(S.save(again, "beside").name, "cuirass_improved_3.glb")
        self.assertEqual(self.binned, {})
        self.assertEqual(sorted(p.name for p in src.parent.iterdir()),
                         ["cuirass.glb", "cuirass_improved.glb", "cuirass_improved_2.glb", "cuirass_improved_3.glb"])

    def test_replace_keeps_the_old_one_in_the_bin(self):
        src = self.model("set", "boot.glb")
        a = self.run_of(src, "a", b"better")
        self.assertEqual(S.save(a, "replace"), src)
        self.assertEqual((src.read_bytes(), self.binned), (b"better", {"boot.glb": b"tripo"}))
        b = self.run_of(None, "b", b"painted", parent=a)   # (then repainted: the file is still ours)
        S.save(b, "replace")
        self.assertEqual((src.read_bytes(), self.binned), (b"painted", {"boot.glb": b"better"}))
        src.write_bytes(b"made again")
        with self.assertRaisesRegex(ValueError, "saveChanged"):
            S.save(a, "replace")
        self.assertEqual(src.read_bytes(), b"made again")

    def test_worn_piece_goes_with_its_mask(self):
        src = self.model("character", "hero", "armor", "helmet.glb")
        for x in (".mask.json", ".base_mask.json", ".fit.json", ".src.glb"):
            src.with_suffix(x).write_bytes(b"old" + x.encode())
        a = self.run_of(src, "a", b"better")
        (a / "result.mask.json").write_bytes(b"new mask")
        with self.assertRaisesRegex(ValueError, "saveWorn"):
            S.save(a, "beside")
        S.save(a, "replace")
        self.assertEqual(src.read_bytes(), b"better")
        self.assertEqual(src.with_suffix(".mask.json").read_bytes(), b"new mask")
        self.assertEqual(src.with_suffix(".src.glb").read_bytes(), b"old.src.glb")
        self.assertEqual(sorted(self.binned), ["helmet.base_mask.json", "helmet.glb", "helmet.mask.json"])
        self.assertEqual(sorted(p.name for p in src.parent.iterdir()),
                         ["helmet.fit.json", "helmet.glb", "helmet.mask.json", "helmet.src.glb"])

    def test_a_run_made_before(self):
        src = self.model("set", "greave.glb")
        a = self.run_of(src, "a", b"better")
        (a / "origin.json").unlink()
        with self.assertRaisesRegex(ValueError, "invalid"):
            S.save(a, "beside")
        self.assertEqual(S.save(a, "beside", str(src)).name, "greave_improved.glb")

    def test_working_folders_go_only_when_saved(self):
        src = self.model("set", "belt.glb")
        before = self.run_of(src, "before", b"an attempt")
        old = time.time() - 60
        os.utime(before / "result.glb", (old, old))
        a = self.run_of(src, "a", b"better")
        other = self.run_of(self.model("set", "boot.glb"), "other", b"not saved")
        self.assertEqual(S.drop(a), [])
        S.save(a, "beside")
        b = self.run_of(None, "b", b"painted", parent=a)
        self.assertEqual(S.drop(b), [])   # (the repaint is shown and not saved)
        done = S.save(b, "beside")
        self.assertEqual(S.drop(b, busy=["a"]), [])
        kept = done.read_bytes()
        done.unlink()
        self.assertEqual(S.drop(b), [])   # (the saved file is gone: the only copy stays)
        done.write_bytes(kept)
        later = self.run_of(src, "later", b"running after it")
        os.utime(later / "result.glb", (time.time() + 60,) * 2)
        self.assertEqual(sorted(S.drop(b)), ["a", "b", "before"])
        self.assertTrue(other.is_dir() and later.is_dir())

    def test_sweep_after_a_day(self):
        src = self.model("set", "belt.glb")
        a = self.run_of(src, "a", b"better")
        S.save(a, "beside")
        S.sweep(self.work)
        self.assertTrue(a.is_dir())
        old = time.time() - 2 * S.DAY
        os.utime(a / "saved.json", (old, old))
        S.sweep(self.work)
        self.assertFalse(a.exists())


if __name__ == "__main__":
    unittest.main()
