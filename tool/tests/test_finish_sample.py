"""«Improve equipment» -> Assistant: the reference as a step of its own (tool/web/finish_chat.py). The artist, Blender and the AI
are stand-ins: what goes to them, what the user is shown, what may be carved.

    D:/conda/envs/sf3d/python.exe -X utf8 -m unittest tool.tests.test_finish_sample     (from the repo's root)"""
import json
import shutil
import sys
import tempfile
import threading
import types
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
from PIL import Image, ImageDraw

TOOL = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(TOOL), str(TOOL / "web"), str(TOOL / "armor_chat"), str(TOOL / "armor_finish"), str(TOOL / "armor_finish" / "_deps")]
from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import engines  # noqa: E402
import finish_chat as C  # noqa: E402
import finish_lang as L  # noqa: E402
import pics  # noqa: E402
import refgen  # noqa: E402

BG = (21, 25, 33)


def figure(view, size=1000):
    """one view of a made-up piece: its own outline and a badge of its own colour, so that no two look alike"""
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    box, badge = {"front": ((250, 50, 750, 950), (560, 200)), "left": ((330, 50, 700, 950), (380, 600)), "back": ((250, 50, 750, 950), (320, 700)),
                  "right": ((300, 50, 670, 950), (560, 200)), "top": ((250, 310, 750, 690), (480, 560))}[view]
    d.rounded_rectangle(box, 60, fill=(120, 124, 130, 255))
    d.rectangle((*badge, badge[0] + 90, badge[1] + 90), fill={"front": (210, 40, 40, 255), "back": (40, 200, 60, 255), "left": (40, 80, 220, 255),
                                                             "right": (230, 200, 40, 255), "top": (200, 60, 200, 255)}[view])
    return im


class Order(unittest.TestCase):
    """what the artist is told"""
    s = {"kind": "helmet", "messages": [{"who": "you", "text": "Забрало уже"}, {"who": "you", "text": "Нарисовать образец", "own": True}, {"who": "ai", "text": "no"}]}

    def test_the_usual_brief_goes_as_the_tried_english_one(self):
        for own in ("", "  ", *L.TEXTS["aiBrief"]):
            text = C.order(self.s, ["front", "left", "back", "top"], own)
            self.assertIn(C.BRIEF, text)
        self.assertIn("(helmet) four times: from the front (top left), from its left side (top right), from the back (bottom left), from straight above", text)
        self.assertIn("Забрало уже", text)
        self.assertNotIn("Нарисовать образец", text)   # (a button's words are no wish)

    def test_the_user_s_own_brief_takes_its_place(self):
        text = C.order(self.s, ["front", "left", "back", "right", "top"], "Ржавое железо")
        self.assertIn("What the drawing should be like: Ржавое железо", text)
        self.assertNotIn(C.BRIEF, text)
        self.assertIn("five times", text)
        self.assertIn("from its right side (bottom left), from straight above with its front towards the bottom edge (bottom middle)", text)

    def test_a_redraw_keeps_the_drawing_and_changes_what_was_asked(self):
        text = C.order(self.s, ["front", "left", "back", "top"], "", 1, True, "Убери полоску на носу")
        self.assertIn("The second attached picture is your drawing of it from before", text)
        self.assertIn("The attached picture from number 3 on are the user's", text)
        self.assertIn("change now: Убери полоску на носу", text)


class Sheet(unittest.TestCase):
    """the piece's own views on one picture, and the drawing found on it again"""

    def folder(self, d, views):
        for v in views:
            figure(v).save(Path(d) / f"view_{v}.png")
        return Path(d)

    def test_a_piece_of_one_side_is_shown_from_both(self):
        with tempfile.TemporaryDirectory() as d:
            at = self.folder(d, ("front", "left", "back", "right", "top"))
            self.assertEqual(pics.sheet_views(at), ["front", "left", "back", "right", "top"])
            pics.model_sheet(at, at / "sheet.png", pics.sheet_views(at))
            with Image.open(at / "sheet.png") as im:
                self.assertEqual(im.size, (2280, 1520))
            pics.ImageOps.mirror(Image.open(at / "view_left.png")).save(at / "view_right.png")   # (a leaning helmet: both sides look the same)
            self.assertEqual(pics.sheet_views(at), ["front", "left", "back", "top"])

    def test_every_view_is_found_where_it_was_put(self):
        def plain(im, box, mask, work, session=None):   # (without the cutter's network)
            a = np.asarray(im.crop(box)).astype(int)
            out = np.dstack([a.astype(np.uint8), ((np.abs(a - BG).max(2) > 16) * 255).astype(np.uint8)])
            return Image.fromarray(out), session

        with tempfile.TemporaryDirectory() as d, mock.patch.object(pics, "cut", plain):
            at = self.folder(d, ("front", "left", "back", "right", "top"))
            views = pics.sheet_views(at)
            pics.model_sheet(at, at / "sheet.png", views)
            got = pics.align(at / "sheet.png", at, "s", False, "view_", views)
            self.assertEqual(sorted(g["view"] for g in got), sorted(views))
            for g in got:
                a, b = np.asarray(Image.open(at / g["file"]).resize((200, 200))).astype(int), np.asarray(figure(g["view"], 1000).resize((200, 200))).astype(int)
                self.assertLess(np.abs(a - b)[b[..., 3] > 250].mean(), 12, g["view"])


    def test_a_part_that_hangs_apart_belongs_to_its_view(self):
        im = Image.new("RGB", (1200, 1200), BG)
        d = ImageDraw.Draw(im)
        for x, y in ((100, 60), (700, 60), (700, 660)):
            d.rectangle((x, y, x + 380, y + 480), fill=(120, 124, 130))
        d.rectangle((100, 660, 480, 960), fill=(120, 124, 130))   # (a cuirass from behind: the black opening is the backdrop's colour)
        d.rectangle((120, 1000, 460, 1140), fill=(120, 124, 130))
        got = [b for b, _ in pics.objects(im, 4)]
        self.assertEqual(len(got), 4)
        self.assertTrue(any(abs(b[1] - 660) < 6 and abs(b[3] - 1141) < 6 for b in got), got)
        self.assertEqual(pics.grouped([(0, 0, 50, 40), (10, 30, 40, 60), (60, 0, 90, 60)], (100, 60)), [0, 0, 2])   # (one box in another's)
        row = [(x, 100, x + 200, 500) for x in (0, 250, 500, 750)]
        self.assertEqual(len(set(pics.grouped(row, (1000, 1000), 4))), 4)   # (drawn in a row after all: they stay four)


class Flow(unittest.TestCase):
    """the talk: drawn, looked at, and only then corrected"""

    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.d, True)
        (self.d / "piece.glb").write_bytes(b"glTF")
        self.cfg = {"work_dir": str(self.d), "openrouter_key": "k", "openrouter_image_model": "maker/picture", "blender_exe": "b"}
        self.asked, self.ran = [], []

        def execute(t, folder, cmd):
            self.ran.append(cmd[-1])
            if cmd[-2:] == ["prepare", str(folder)]:
                np.savez(folder / "base.npz", v=np.zeros((3, 3)))
                (folder / "piece.json").write_text(json.dumps({"symmetric": True}))
            elif cmd[-1] == "views":
                for v in ("front", "left", "back", "top"):
                    figure(v).save(folder / f"view_{v}.png")
                (folder / "report.json").write_text("{}")
            else:
                raise RuntimeError("nothing is built here")

        tasks = types.SimpleNamespace(tasks={}, submit=lambda t: (t.go(), t)[1])

        class Task:
            def __init__(self, kind, title, fn, gpu, meta):
                self.id, self.fn, self.meta, self.status, self.lines, self.error, self.result = "1", fn, meta, "done", [], None, None

            def go(self):
                try:
                    self.result = self.fn(self)
                except Exception as e:
                    self.error = str(e)
                C_tasks.append(self)

            check = lambda self: None
            set_lines = lambda self, x: setattr(self, "lines", x)
            set_progress = lambda self, x: None

        C_tasks = self.tasks = []
        FA = self.FA = types.SimpleNamespace(KINDS={"helmet"}, execute=execute, finish_save=None)
        app = FastAPI()

        def painter(prompt, images, out, *a, **k):
            self.asked.append(("codex", prompt, [Path(p).name for p in images]))
            self.paint(images, out)

        def paid(key, model, prompt, images, out, aspect=None):
            self.asked.append((model, prompt, [Path(p).name for p in images], key, aspect))
            self.paint(images, out)

        self.paint = lambda images, out: shutil.copyfile(images[0], out)
        self.fits = ["front", "left", "back"]
        for p in (mock.patch.object(C.T, "load_config", lambda **k: self.cfg), mock.patch.object(refgen, "codex_image", painter),
                  mock.patch.object(refgen, "openrouter_image", paid), mock.patch.object(refgen, "spent", lambda m: {"last": 0.04}),
                  mock.patch.object(engines, "available", lambda c: {"claude": True, "codex": True, "openrouter": bool(c["openrouter_key"])}),
                  mock.patch.object(engines, "ask", lambda *a: ('{"say": "ok", "done": true}', {})),
                  mock.patch.object(pics, "align", lambda path, folder, tag, *a, **k: [{"view": v, "file": f"ref_{tag}_{v}.png"} for v in self.fits]),
                  mock.patch.object(C.cells, "make", lambda *a, **k: None), mock.patch.object(pics, "follow", lambda *a, **k: None),
                  mock.patch.object(C.cells, "words", lambda *a: []), mock.patch.object(C.cells, "tiles", lambda *a: []), mock.patch.object(pics, "sheet", lambda *a: [])):
            p.start()
            self.addCleanup(p.stop)
        C.mount(app, tasks, Task, lambda p: Path(p), FA)
        self.web = TestClient(app)

    def post(self, code=200, **body):
        r = self.web.post("/api/equip/finish/chat", json=body)
        self.assertEqual(r.status_code, code, r.text)
        return r.json()

    def talk(self, key):
        return self.web.get("/api/equip/finish/chat/" + key).json()["messages"]

    def test_a_drawing_waits_for_the_user_and_the_button_takes_it(self):
        key = self.post(path=str(self.d / "piece.glb"), kind="helmet", draw=True, painter="codex")["chat"]
        m = self.talk(key)[-1]
        self.assertEqual((m["proposal"], m["views"], m["missing"], m["pics"], m["sheet"], m["by"]),
                         (1, ["front", "left", "back"], ["top"], ["sample_1.png"], "sample_1_sheet.png", "Codex"))
        self.assertEqual(self.asked[0][2], ["sample_1_sheet.png"])
        self.assertTrue(self.tasks[-1].result["sample"].endswith("sample_1.png"))
        self.assertEqual(self.ran, [self.ran[0], "views"])   # (nothing is carved or built yet)
        s = json.loads((self.d / "armor_chat" / key / "session.json").read_text(encoding="utf-8"))
        self.assertEqual(s["refs"], {})
        self.post(chat=key, accept=1, engine="codex", passes=1)
        s = json.loads((self.d / "armor_chat" / key / "session.json").read_text(encoding="utf-8"))
        self.assertEqual(s["refs"], {v: f"ref_sample_1_{v}.png" for v in self.fits})
        self.assertIn("drawn_1", self.ran)   # (the carving was called)

    def test_a_redraw_shows_the_last_one_and_the_wish(self):
        key = self.post(path=str(self.d / "piece.glb"), kind="helmet", draw=True, painter="codex", brief="Ржавое железо")["chat"]
        self.post(chat=key, draw=True, painter="codex", again=1, text="Убери полоску")
        self.assertEqual(self.asked[1][2], ["sample_2_sheet.png", "sample_1.png"])
        self.assertIn("change now: Убери полоску", self.asked[1][1])
        self.post(chat=key, draw=True, painter="codex", again=2)   # (no words: another try from the piece itself)
        self.assertEqual(self.asked[2][2], ["sample_3_sheet.png"])
        self.assertEqual([m["proposal"] for m in self.talk(key) if m.get("proposal")], [1, 2, 3])

    def test_openrouter_draws_with_the_chosen_model_and_its_price_is_kept(self):
        key = self.post(path=str(self.d / "piece.glb"), kind="helmet", draw=True, painter="openrouter")["chat"]
        model, _, images, k, aspect = self.asked[0]
        self.assertEqual((model, images, k, aspect), ("maker/picture", ["sample_1_sheet.png"], "k", "1:1"))
        self.post(chat=key, draw=True, painter="openrouter", painter_model="other/one")
        self.assertEqual(self.asked[1][0], "other/one")
        self.assertEqual(self.web.get("/api/equip/finish/chat/" + key).json()["cost"], 0.08)
        self.cfg["openrouter_key"] = ""
        self.post(400, chat=key, draw=True, painter="openrouter")

    def test_a_drawing_that_does_not_fit_cannot_be_taken(self):
        self.fits = []
        key = self.post(path=str(self.d / "piece.glb"), kind="helmet", draw=True, painter="codex")["chat"]
        self.assertEqual(self.talk(key)[-1]["text"], L.label("aiDrawnBad"))
        self.post(400, chat=key, accept=1, engine="codex", passes=1)
        self.post(400, chat=key, accept=7, engine="codex", passes=1)
        self.post(400, chat=key, draw=True, painter="claude")

    def test_the_carved_piece_is_not_lost_when_nobody_checks_it(self):
        key = self.post(path=str(self.d / "piece.glb"), kind="helmet", draw=True, painter="codex")["chat"]

        def execute(t, folder, cmd):
            self.ran.append(cmd[-1] if cmd[-1] != str(folder) else cmd[-2])
            (folder / "report.json").write_text('{"notes": [], "overlap": 0, "built": [], "triangles": 8}')
            (folder / "out").mkdir(exist_ok=True)
            (folder / "out" / "result.glb").write_bytes(b"glTF")
            (folder / "out" / "stats.json").write_text('{"after": 8}')

        def busy(*a):
            raise engines.Refused("codexBusy", "at capacity")
        read = lambda p: json.loads(Path(p).read_text())
        for p in (mock.patch.multiple(self.FA, create=True, execute=execute, read=read, rebuild_mask=lambda *a: None, finish_save=mock.Mock(),
                                      result=lambda run, stats, src: {"id": run.name, "after": 8}),
                  mock.patch.object(engines, "ask", busy), mock.patch.object(pics, "glance", lambda *a: None), mock.patch.object(C.carving, "closed_above", lambda f: False)):
            p.start()
            self.addCleanup(p.stop)
        self.ran.clear()
        self.post(chat=key, accept=1, engine="codex", passes=2)
        m = self.talk(key)[-1]
        self.assertIsNone(self.tasks[-1].error)
        self.assertEqual((m["text"], m["version"], m.get("error")), (L.label("codexBusy") + " " + L.label("aiUnchecked"), 1, None))
        self.assertEqual(self.ran, ["views", "drawn_1", "build", "finish", "publish"])

    def test_an_artist_that_fails_says_why(self):
        def no(images, out):
            raise RuntimeError("лимит исчерпан")
        self.paint = no
        key = self.post(path=str(self.d / "piece.glb"), kind="helmet", draw=True, painter="codex")["chat"]
        m = self.talk(key)[-1]
        self.assertEqual((m["text"], m["error"]), ("лимит исчерпан", True))


class Codex(unittest.TestCase):
    """Codex draws and forgets to copy the picture: it is taken from its own folder, from whichever model drew it"""
    def run_codex(self, runs):
        import types
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        d, left = Path(d.name), list(runs)

        def run(cmd, **k):
            sid, code, said, draws = left.pop(0)
            if draws:
                (d / "generated_images" / sid).mkdir(parents=True)
                Image.effect_noise((64, 64), 60).save(d / "generated_images" / sid / "exec-1.png")
            return types.SimpleNamespace(returncode=code, stdout="", stderr=f"--------\n\x1b[1msession id:\x1b[0m {sid}\n--------\n{said}")

        out = d / "talk" / "sample_1.png"
        for p in (mock.patch.dict("os.environ", CODEX_HOME=str(d)), mock.patch.object(refgen, "codex_exe", lambda: "codex"),
                  mock.patch.object(refgen, "_codex_models", lambda: ["a", "b", "c"]), mock.patch.object(refgen, "_codex_refused", set()),
                  mock.patch.object(refgen.subprocess, "run", run)):
            p.start()
            self.addCleanup(p.stop)
        try:
            refgen.codex_image("draw", [], out)
        except RuntimeError as e:
            return out, len(left), e
        return out, len(left), None

    def test_the_picture_is_taken_from_the_model_that_drew_it(self):
        ids = [f"01a2b182-ef65-72a0-9943-e1f54970ef2{i}" for i in range(3)]
        no = "model is not supported when using Codex"
        out, left, e = self.run_codex([(ids[0], 1, no, False), (ids[1], 1, "stream closed; " + no, True), (ids[2], 0, "", False)])
        self.assertIsNone(e)
        self.assertTrue(out.is_file())
        self.assertEqual(left, 1)   # (nothing more is asked once a picture is there)

    def test_what_codex_said_is_kept_when_nothing_was_drawn(self):
        out, _, e = self.run_codex([("01a2b182-ef65-72a0-9943-e1f54970ef21", 0, "usage limit reached", False)])
        self.assertIsNotNone(e)
        self.assertIn("usage limit reached", (out.parent / "sample_1_codex.txt").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
