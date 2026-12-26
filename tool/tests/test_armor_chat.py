"""The equipment assistant without an AI and without Blender: what an answer may hold, how it is merged, how the programs
of the subscriptions are asked. Run: python tool/tests/test_armor_chat.py"""
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

TOOL = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(TOOL / "armor_chat"), str(TOOL)]
import engines as E  # noqa: E402
import program as P  # noqa: E402

PLATE = {"id": "brow", "type": "plate", "view": "front", "outline": [[520, 300], [700, 280], [690, 340], [520, 350]], "material": "steel"}
STEEL = {"steel": {"color": "#4A4c50", "edge": "#b4b8be", "metal": 0.9, "rough": 0.3}}


class Answers(unittest.TestCase):
    def test_json_is_found_in_a_talkative_answer(self):
        a = P.extract('Here is {my plan}:\n```json\n{"say": "ok {x}", "set": []}\n```\nDone.')
        self.assertEqual(a["say"], "ok {x}")
        with self.assertRaises(ValueError):
            P.extract("I cannot do that")

    def test_a_part_is_added_replaced_and_removed(self):
        prog, bad = P.merge(None, {"materials": STEEL, "set": [PLATE]})
        self.assertEqual((len(prog["parts"]), bad), (1, []))
        self.assertEqual(prog["materials"]["steel"]["color"], "#4a4c50")
        prog, bad = P.merge(prog, {"set": [{**PLATE, "height": 40}]})
        self.assertEqual((len(prog["parts"]), prog["parts"][0]["height"], bad), (1, 40, []))
        prog, bad = P.merge(prog, {"remove": ["brow"]})
        self.assertEqual((prog["parts"], bad), ([], []))

    def test_the_good_half_of_an_answer_is_kept_and_the_bad_one_told(self):
        prog, bad = P.merge(None, {"materials": {**STEEL, "rust": {"color": "red"}}, "set": [
            PLATE, {**PLATE, "id": "a", "material": "gold"}, {**PLATE, "id": "b", "outline": [[1, 2]]}, {**PLATE, "id": "c", "outline": [["side", 1, 2]] * 4},
            {"type": "plate"}, {**PLATE, "id": "d", "type": "sphere"}, "nonsense", {**PLATE, "id": "e", "outline": [[1, "x"], [2, 3], [4, 5]]}]})
        self.assertEqual([p["id"] for p in prog["parts"]], ["brow"])
        self.assertEqual(len(bad), 8)

    def test_an_old_program_is_not_touched_by_a_broken_answer(self):
        old, _ = P.merge(None, {"materials": STEEL, "set": [PLATE]})
        copy = json.dumps(old)
        for a in ({"set": "all"}, {"remove": 3}, {"materials": []}, {"shape": "x"}, {"set": [None]}, {"base": 7}):
            new, _ = P.merge(old, a)
            self.assertEqual(json.dumps(new["parts"]), json.dumps(old["parts"]))
        self.assertEqual(json.dumps(old), copy)

    def test_numbers_stay_in_their_limits(self):
        prog, _ = P.merge(None, {"materials": STEEL, "set": [{**PLATE, "height": 1e9, "bevel": -4}, {"id": "r", "type": "round", "view": "left", "at": [5000, 5], "profile": [[9e9, 0], [3, 3]]}]})
        self.assertEqual((prog["parts"][0]["height"], prog["parts"][0]["bevel"]), (90, 0.5))
        self.assertEqual((prog["parts"][1]["at"], prog["parts"][1]["profile"][0]), ([1200, 5], [500, 0]))
        _, bad = P.merge(None, {"materials": STEEL, "set": [{**PLATE, "height": float("nan")}, {**PLATE, "height": True}]})
        self.assertEqual(len(bad), 2)

    def test_a_smooth_base_needs_its_material(self):
        prog, bad = P.merge(None, {"base": "smooth"})
        self.assertEqual((prog["base"], len(bad)), ("keep", 1))
        prog, bad = P.merge(None, {"base": "smooth", "base_material": "none", "materials": {**STEEL, "gap": {"color": "#202020"}, "glow": {"color": "#000001", "glow": 1}}})
        self.assertEqual((prog["base"], prog["base_material"], len(bad)), ("smooth", "gap", 2))
        prog, bad = P.merge(None, {"base": "smooth", "base_material": "steel", "materials": STEEL})
        self.assertEqual((prog["base"], bad), ("smooth", []))

    def test_a_carved_base_is_only_for_a_piece_with_a_drawing(self):
        prog, bad = P.merge(None, {"base": "drawn"})
        self.assertEqual((prog["base"], len(bad)), ("keep", 1))
        carved = {**P.EMPTY, "base": "drawn", "drawing": 2}
        prog, bad = P.merge(carved, {"done": True})   # (the usual right answer: nothing to add)
        self.assertEqual((prog["base"], prog["drawing"], prog["parts"], bad), ("drawn", 2, [], []))
        prog, bad = P.merge(carved, {"materials": STEEL, "set": [PLATE], "drawing": 7})   # (which drawing it is is not the AI's to say)
        self.assertEqual((prog["base"], prog["drawing"], len(prog["parts"]), bad), ("drawn", 2, 1, []))
        prog, _ = P.merge(P.merge(carved, {"base": "keep"})[0], {"base": "drawn"})   # (away from it and back)
        self.assertEqual((prog["base"], prog["drawing"]), ("drawn", 2))

    def test_cells_stand_in_for_an_outline(self):
        plate = {"id": "p", "type": "plate", "material": "steel"}
        prog, bad = P.merge(None, {"materials": STEEL, "set": [{**plate, "view": "front", "cells": [3, 4]}, {**plate, "id": "q", "cells": {"front": [1], "left": [7, 8]}}]})
        self.assertEqual(([p["cells"] for p in prog["parts"]], bad), ([[3, 4], {"front": [1], "left": [7, 8]}], []))
        _, bad = P.merge(None, {"materials": STEEL, "set": [{**plate, "view": "front", "cells": ["a"]}, {**plate, "view": "front", "cells": [True]}, {**plate, "cells": {"behind": [1]}}]})
        self.assertEqual(len(bad), 3)

    def test_details_come_after_the_parts_they_lie_on(self):
        a, b, c = {**PLATE, "id": "a", "on": "b"}, {**PLATE, "id": "b", "on": "c"}, {**PLATE, "id": "c"}
        prog, bad = P.merge(None, {"materials": STEEL, "set": [a, b, c]})
        self.assertEqual(([p["id"] for p in prog["parts"]], bad), (["c", "b", "a"], []))
        prog, _ = P.merge(None, {"materials": STEEL, "set": [{**PLATE, "id": "a", "on": "b"}, {**PLATE, "id": "b", "on": "a"}]})   # (a ring)
        self.assertEqual(sorted(p["id"] for p in prog["parts"]), ["a", "b"])
        _, bad = P.merge(None, {"materials": STEEL, "set": [{**PLATE, "on": "nobody"}]})
        self.assertEqual(len(bad), 1)

    def test_points_of_several_views_make_a_wrapped_plate(self):
        prog, bad = P.merge(None, {"materials": STEEL, "set": [{"id": "w", "type": "plate", "outline": [["front", 600, 300], ["left", 100, 300], ["left", 100, 360]]}]})
        self.assertEqual((bad, prog["parts"][0]["around"]), ([], "vertical"))


class Drawing(unittest.TestCase):
    """what is read off the user's drawing: is a middle line a gap between two plates or not"""

    def program(self, side="both"):
        half = {**PLATE, "id": "nose", "side": side, "outline": [[510, 600], [600, 590], [560, 760], [510, 760]]}
        return P.merge(None, {"materials": STEEL, "set": [half]})[0]

    def closed(self, line):
        import numpy as np
        import pics
        from PIL import Image
        a = np.zeros((1000, 1000, 4), np.uint8)
        a[100:900, 200:800] = (120, 120, 125, 255)
        if line:
            a[100:900, 496:505, :3] = 30
        with tempfile.TemporaryDirectory() as d:
            Image.fromarray(a).save(Path(d) / "ref.png")
            prog = self.program()
            return pics.close_middle(Path(d), {"front": "ref.png"}, prog), prog["parts"][0]

    def test_two_halves_become_one_plate_where_the_drawing_has_no_gap(self):
        said, p = self.closed(False)
        self.assertEqual((len(said), p["side"]), (1, "middle"))
        self.assertEqual((p["outline"][0], p["outline"][-1]), ([500, 600], [500, 760]))
        self.assertEqual(sorted(x for x, _ in p["outline"]), [500, 500, 560, 600])

    def test_a_drawn_gap_stays(self):
        said, p = self.closed(True)
        self.assertEqual((said, p["side"]), ([], "both"))

    def test_folds_are_taken_and_checked(self):
        prog, bad = P.merge(None, {"materials": STEEL, "set": [{**PLATE, "folds": [[[600, 290], [600, 345]]]}]})
        self.assertEqual((bad, prog["parts"][0]["folds"]), ([], [[[600, 290], [600, 345]]]))
        _, bad = P.merge(None, {"materials": STEEL, "set": [{**PLATE, "folds": "nose"}]})
        self.assertEqual(len(bad), 1)


class Asking(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.pic = self.dir / "a.png"
        self.pic.write_bytes(b"\x89PNG picture")

    def tearDown(self):
        self.tmp.cleanup()

    def run_claude(self, out, code=0):
        seen = {}

        def run(cmd, **k):
            seen.update(cmd=cmd, **k)
            return types.SimpleNamespace(stdout=out, stderr="", returncode=code)
        with mock.patch.object(E, "claude_exe", lambda: "claude"), mock.patch.object(E.subprocess, "run", run):
            try:
                return E.ask("claude", "RULES", "question", [("front", self.pic)], self.dir), seen
            except E.Refused as e:
                return e, seen

    def test_claude_answers_without_tools(self):
        (text, more), seen = self.run_claude('{"type":"system"}\nnot json\n{"type":"result","is_error":false,"result":"{\\"say\\":1}"}\n')
        self.assertEqual((text, more), ('{"say":1}', {}))
        self.assertEqual(seen["cmd"][seen["cmd"].index("--tools") + 1], "")
        body = json.loads(seen["input"])["message"]["content"]
        self.assertEqual([c["type"] for c in body], ["text", "image", "text"])

    def test_what_went_wrong_has_a_name(self):
        for said, key in (("Failed to authenticate: this login reached its time limit", "claudeLogin"), ("You've hit your limit", "limitOver"), ("strange", "aiFailed")):
            e, _ = self.run_claude(json.dumps({"type": "result", "is_error": True, "result": said}), 1)
            self.assertEqual(e.key, key)

    def test_a_program_that_is_signed_out_is_named(self):
        def run(cmd, **k):
            return types.SimpleNamespace(stdout='{"loggedIn": false}' if cmd[0] == "claude" else "Logged in using ChatGPT", stderr="", returncode=0)
        with mock.patch.object(E, "claude_exe", lambda: "claude"), mock.patch.object(E.R, "codex_exe", lambda: "codex"), mock.patch.object(E.subprocess, "run", run):
            self.assertEqual(E.signed_out(), ["claude"])

    def test_codex_looks_from_a_read_only_sandbox(self):
        seen = []

        def run(cmd, **k):
            seen.append(cmd)
            if "-m" not in cmd:
                return types.SimpleNamespace(stdout="", stderr="The model is not supported when using Codex", returncode=1)
            Path(cmd[cmd.index("-o") + 1]).write_text('{"done": true}', encoding="utf-8")
            return types.SimpleNamespace(stdout="", stderr="", returncode=0)
        with mock.patch.object(E.R, "codex_exe", lambda: "codex"), mock.patch.object(E.R, "_codex_models", lambda: ["", "b"]), \
                mock.patch.object(E.R, "_codex_refused", set()), mock.patch.object(E.subprocess, "run", run):
            text, _ = E.ask("codex", "RULES", "question", [("front", self.pic)], self.dir)
        self.assertEqual((text, len(seen)), ('{"done": true}', 2))
        self.assertEqual(seen[0][seen[0].index("--sandbox") + 1], "read-only")

    def test_a_busy_model_gives_way_and_another_s_sign_in_is_not_codex_s(self):
        noise = 'ERROR rmcp::transport::worker: worker quit with fatal: AuthRequired(resource "https://a/oauth") login\n'
        for said, key, tried in (("ERROR: Selected model is at capacity. Please try a different model.", "codexBusy", ["a", "b"]),
                                 ("ERROR: exceeded retry limit, last status: 429 Too Many Requests", "codexBusy", ["a", "b"]), ("\x1b[31mNot logged in\x1b[0m", "codexLogin", ["a"]),
                                 ("You've hit your usage limit", "limitOver", ["a"]), ("strange", "aiFailed", ["a"])):
            seen = []

            def run(cmd, **k):
                seen.append(cmd[cmd.index("-m") + 1])
                return types.SimpleNamespace(stdout="", stderr=noise + said, returncode=1)
            with mock.patch.object(E.R, "codex_exe", lambda: "codex"), mock.patch.object(E.R, "_codex_models", lambda: ["a", "b"]), \
                    mock.patch.object(E.R, "_codex_refused", set()), mock.patch.object(E.R, "_codex_busy", {}) as busy, mock.patch.object(E.subprocess, "run", run):
                with self.assertRaises(E.Refused) as got:
                    E.ask("codex", "RULES", "question", [], self.dir)
                self.assertEqual((got.exception.key, seen, sorted(busy)), (key, tried, tried if key == "codexBusy" else []))

    def test_the_texts_of_every_refusal_exist(self):
        sys.path.insert(0, str(TOOL / "web"))
        import finish_lang
        for k in ("noClaude", "noCodex", "noRouter", "claudeLogin", "codexLogin", "limitOver", "codexBusy", "aiFailed", "aiSlow", "aiUnchecked", "aiWords", "aiBusy", "aiPicture", "aiEmpty"):
            self.assertTrue(all(finish_lang.TEXTS[k]), k)


if __name__ == "__main__":
    unittest.main()
