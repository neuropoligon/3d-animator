"""Clips by a description (tool/text_motion.py): the phrase, the loop, the clips kept. No graphics card, no Blender.
    python -m unittest tool.tests.test_text_motion
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import text_motion as TM  # noqa: E402


def walk(seconds=5.0, step=1.1, speed=1.2, turn=0.0, seed=0):
    """A made take: the legs swing every `step` seconds, the hips go forward and may turn; a little noise"""
    n = int(seconds * TM.FPS)
    t = np.arange(n) / TM.FPS
    r = np.random.default_rng(seed)
    yaw = turn * t
    rot = np.zeros((n, TM.JOINTS, 4))
    rot[..., 3] = 1
    rot[:, 0] = TM._yaw(yaw)
    for j, a in ((20, .5), (25, -.5), (8, -.3), (14, .3)):
        x = a * np.sin(2 * np.pi * t / step + r.normal(0, .02)) / 2
        rot[:, j] = np.stack([np.sin(x), 0 * x, 0 * x, np.cos(x)], -1)
    way = np.stack([np.sin(yaw), 0 * yaw, np.cos(yaw)], -1) * speed / TM.FPS
    pos = np.cumsum(way, axis=0) + np.stack([0 * t, .95 + .02 * np.cos(4 * np.pi * t / step), 0 * t], -1)
    return pos, rot


class Phrase(unittest.TestCase):
    def test_a_person(self):
        self.assertEqual(TM.tidy('"A goblin crouches low, looking around"'), "A person crouches low, looking around.")
        self.assertEqual(TM.tidy("An old mage raises both arms."), "An old person raises both arms.")
        self.assertEqual(TM.tidy("The drunk guard sways."), "A drunk person sways.")
        self.assertEqual(TM.tidy("limps forward slowly"), "A person limps forward slowly.")
        self.assertEqual(TM.tidy("<think>hm\nhm</think>\nPrompt: A person sits down."), "A person sits down.")

    def test_the_book_and_english_need_nobody(self):
        with mock.patch.object(TM, "translators", side_effect=AssertionError("asked")):
            self.assertEqual(TM.translate(TM.BOOK[0]["ru"], {}, Path(".")), TM.BOOK[0]["prompt"])
            self.assertEqual(TM.translate("A person waves.", {}, Path(".")), "A person waves.")

    def test_nobody_to_translate(self):
        with mock.patch.object(TM, "translators", return_value=[]):
            with self.assertRaises(TM.Refused) as e:
                TM.translate("машет рукой", {}, Path("."))
        self.assertEqual(e.exception.key, "tm_no_translator")

    def test_a_bad_answer_is_not_a_prompt(self):
        with mock.patch.object(TM, "translators", return_value=["local"]), mock.patch.object(TM, "_ask_local", return_value="Человек машет"):
            with self.assertRaises(TM.Refused) as e:
                TM.translate("машет рукой", {}, Path("."))
        self.assertEqual(e.exception.key, "tm_llm_failed")

    def test_every_message_has_a_text(self):
        import re
        keys = set(re.findall(r'"(tm_[a-z_]+)"', (TM.ROOT / "text_motion.py").read_text(encoding="utf-8")))
        for lang in ("ru", "en"):
            have = json.loads((TM.ROOT / "lang" / f"{lang}.json").read_text(encoding="utf-8"))
            self.assertEqual([k for k in keys if "web." + k not in have], [], lang)

    def test_book(self):
        for b in TM.BOOK:
            self.assertTrue(TM.is_english(b["prompt"]) and TM.tidy(b["prompt"]) == b["prompt"], b["id"])
            self.assertTrue(1 <= b["seconds"] <= TM.LONGEST)


class Loop(unittest.TestCase):
    def far(self, a, b):   # degrees between two poses, the worst joint
        return float(np.degrees(2 * np.arccos(np.clip(np.abs((a * b).sum(-1)), 0, 1))).max())

    def check(self, **k):
        pos, rot = walk(**k)
        p, r, _ = TM.cut_loop(pos, rot)
        self.assertGreaterEqual(len(p), int(.9 * TM.FPS))
        np.testing.assert_allclose(p[0], p[-1])
        np.testing.assert_allclose(r[0], r[-1])
        np.testing.assert_allclose(np.linalg.norm(r, axis=-1), 1, atol=1e-9)
        steps = [self.far(r[i], r[i + 1]) for i in range(len(r) - 1)]
        self.assertLess(max(steps[-9:]), 1.6 * max(steps[:-9]))          # no jerk at the seam
        self.assertLess(np.ptp(p[:, [0, 2]], axis=0).max(), .12)        # it stays in place
        return p, r

    def test_straight(self):
        p, r = self.check()
        n = (len(p) - 1) / TM.FPS / 1.1                                  # whole strides
        self.assertAlmostEqual(n, round(n), delta=.08)

    def test_turning_walk_faces_one_way(self):
        _, r = self.check(turn=.5)
        self.assertLess(np.ptp(np.degrees(TM._heading(r[:, 0]))), 8)

    def test_not_a_pause(self):
        pos, rot = walk(6)
        still = 60                                                       # two seconds of standing at the end
        rot[-still:], pos[-still:] = rot[-still], pos[-still]
        p, r, _ = TM.cut_loop(pos, rot)
        self.assertGreater(max(self.far(r[i], r[i + 1]) for i in range(len(r) - 1)), 1)

    def test_too_short(self):
        with self.assertRaises(TM.Refused):
            TM.cut_loop(*walk(1.0))


class Kept(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.d = Path(self.tmp.name)
        p = mock.patch.object(TM, "CLIPS", self.d / "ByText")
        p.start()
        self.addCleanup(p.stop)
        self.cfg = {"work_dir": str(self.d / "work")}
        self.glb = self.d / "hero_text.glb"
        dr = TM.draft_dir(self.cfg, "hero")
        dr.mkdir(parents=True)
        (dr / "takes.glb").write_bytes(b"x")
        (dr / "t1.fbx").write_bytes(b"fbx")
        (dr / "draft.json").write_text(json.dumps({"text": "Машет рукой", "en": "A person waves.", "seconds": 3, "loop": False, "place": False,
                                                   "takes": [{"seed": 1, "name": "take_1", "fbx": "t1.fbx", "frames": 90}]}), encoding="utf-8")

    def onto(self, cfg, rigged, clips, out):   # (stands for Blender)
        out.write_bytes(b"glb")
        Path(str(out) + ".json").write_text(json.dumps([{"name": n} for n in clips]), encoding="utf-8")

    def test_keep_twice_and_take_off(self):
        with mock.patch.object(TM, "onto", self.onto):
            a = TM.keep(self.cfg, Path("r"), "hero", self.glb, "take_1")
            b = TM.keep(self.cfg, Path("r"), "hero", self.glb, "take_1")
            self.assertEqual((a["name"], b["name"]), ("mashet_rukoy", "mashet_rukoy_2"))
            self.assertEqual(TM.on_character(self.glb), ["mashet_rukoy", "mashet_rukoy_2"])
            self.assertEqual([(c["name"], c["text"], c["inplace"]) for c in TM.library()],
                             [("mashet_rukoy", "Машет рукой", False), ("mashet_rukoy_2", "Машет рукой", False)])
            # two takes of one phrase are told apart by the clip's name
            self.assertEqual([c["label"] for c in TM.library()], ["Машет рукой (mashet_rukoy)", "Машет рукой (mashet_rukoy_2)"])
            (TM.CLIPS / "mashet_rukoy_2.json").write_text(json.dumps({"text": "Кланяется"}), encoding="utf-8")
            self.assertEqual([c["label"] for c in TM.library()], ["Машет рукой", "Кланяется"])
            TM.rebuild(self.cfg, Path("r"), self.glb, [])
        self.assertEqual(TM.on_character(self.glb), [])
        self.assertFalse(self.glb.exists())
        self.assertEqual(len(TM.library()), 2)

    def test_nothing_half_kept(self):
        with mock.patch.object(TM, "onto", side_effect=TM.Refused("tm_failed", "Blender")):
            with self.assertRaises(TM.Refused):
                TM.keep(self.cfg, Path("r"), "hero", self.glb, "take_1", "wave")
        self.assertEqual(TM.library(), [])

    def test_names(self):
        self.assertEqual(TM.slug("Пьяный шатается и чуть не падает на землю"), "pyanyy_shataetsya_i_chut_ne")
        self.assertEqual(TM.slug("../../x"), "x")
        self.assertEqual(TM.slug("!!!"), "clip")

    def test_the_gallery_has_them(self):
        import anim_gallery as AG
        with mock.patch.object(TM, "onto", self.onto):
            TM.keep(self.cfg, Path("r"), "hero", self.glb, "take_1", "wave")
        mine = [c for c in AG.all_clips() if c[1] == "by_text"]
        self.assertEqual([(c[2], c[3]) for c in mine], [("wave", "Машет рукой")])
        spec = json.loads(AG._spec(mine, {}))
        self.assertEqual([(s["inplace"], s["loop"]) for s in spec.values()], [(False, False)])


if __name__ == "__main__":
    unittest.main()
