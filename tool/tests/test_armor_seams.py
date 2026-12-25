"""Straight plate edges (armor_finish/seams.py) on shapes whose right answer is known. Run with the SF3D interpreter."""
from pathlib import Path
import sys
import unittest

import numpy as np

ROOT = Path(__file__).resolve().parents[1] / "armor_finish"
sys.path[:0] = [str(ROOT), str(ROOT / "_deps")]
import seams


def sheet(height, n=81, cell=2.2, seed=0):
    """A height field on a jittered grid: vertices (mm), faces."""
    rng = np.random.default_rng(seed)
    x, y = np.meshgrid(np.arange(n) * cell, np.arange(n) * cell, indexing="ij")
    inner = np.zeros((n, n), bool)
    inner[1:-1, 1:-1] = True
    x = x + inner * rng.uniform(-0.25, 0.25, x.shape) * cell
    y = y + inner * rng.uniform(-0.25, 0.25, y.shape) * cell
    v = np.stack([x, y, height(x, y)], 2).reshape(-1, 3)
    i = np.arange(n * n).reshape(n, n)
    a, b, c, d = i[:-1, :-1].ravel(), i[1:, :-1].ravel(), i[1:, 1:].ravel(), i[:-1, 1:].ravel()
    return v, np.vstack([np.c_[a, b, c], np.c_[a, c, d]])


# (a slope as generated armour has it: one or two triangles wide; from about three on it counts as a plate of its own)
def step(edge, high=3.6, wide=3.0):
    return lambda x, y: high * np.clip((x - edge(y)) / wide + 0.5, 0, 1)


def unit_(x):
    return x / np.linalg.norm(x, axis=1, keepdims=True).clip(1e-9)


def run(v, f):
    q, work, group, vn, edges, report = seams.straighten(v, f)
    return q, work, edges, report


def off_line(p):
    """How far points lie from their own straight line in plan, mm."""
    c = p[:, :2] - p[:, :2].mean(0)
    return np.abs(c @ np.linalg.svd(c, full_matrices=False)[2][1])


class SeamsTest(unittest.TestCase):
    def top_edge(self, q, edges, high=3.6):
        ids = np.unique(edges)
        p = q[ids]
        p = p[(p[:, 1] > 15) & (p[:, 1] < 160)]
        return p[p[:, 2] > 0.75 * high], p[p[:, 2] < 0.25 * high]

    # (a wandering step between two flat plates becomes a straight one, as high and as wide everywhere)
    def test_wavy_step(self):
        v, f = sheet(step(lambda y: 88 + 0.9 * np.sin(y / 3.0) + 0.6 * np.sin(y / 1.8 + 1)))
        q, work, edges, report = run(v, f)
        self.assertGreaterEqual(report["slopes"], 1)
        top, foot = self.top_edge(q, edges)
        self.assertGreater(len(top), 25)
        self.assertGreater(len(foot), 25)
        self.assertLess(np.percentile(off_line(top), 95), 0.35)
        self.assertLess(np.percentile(off_line(foot), 95), 0.45)
        self.assertLess(np.ptp(np.percentile(top[:, 2], [5, 95])), 0.4)
        self.assertLess(np.ptp(np.percentile(foot[:, 2], [5, 95])), 0.4)

    # (the slope runs out wider for a stretch: it is one even slope all along)
    def test_melted_stretch(self):
        def height(x, y):
            wide = 3 + 1.5 * np.exp(-(((y - 90) / 12) ** 2))
            return 3.6 * np.clip((x - 86.5) / wide, 0, 1)

        v, f = sheet(height)
        q, work, edges, report = run(v, f)
        top, foot = self.top_edge(q, edges)
        there = lambda p: p[(p[:, 1] > 78) & (p[:, 1] < 102)]
        self.assertGreaterEqual(len(there(top)), 4)
        self.assertGreaterEqual(len(there(foot)), 4)
        wide = np.median(there(top)[:, 0]) - np.median(there(foot)[:, 0])
        usual = np.median(top[top[:, 1] < 60][:, 0]) - np.median(foot[foot[:, 1] < 60][:, 0])
        self.assertLess(abs(wide - usual), 0.6)  # (1.5 mm wider in the scan)

    # (a real corner stays a corner)
    def test_corner(self):
        v, f = sheet(step(lambda y: 60 + 0.55 * np.abs(y - 88)))
        q, work, edges, report = run(v, f)
        top, _ = self.top_edge(q, edges)
        for side in (top[top[:, 1] < 80], top[top[:, 1] > 96]):
            self.assertLess(np.percentile(off_line(side), 90), 0.5)

    # (a groove whose two sides wander each on its own: four straight lines, one depth)
    def test_wavy_groove(self):
        def height(x, y):
            left = 84 + 0.5 * np.sin(y / 3.1)
            right = 89 + 0.5 * np.sin(y / 2.3 + 2)
            return -2.4 * np.clip(np.minimum(x - left, right - x) / 1.8, 0, 1)

        v, f = sheet(height)
        q, work, edges, report = run(v, f)
        self.assertGreaterEqual(report["grooves"] + report["slopes"], 1)
        e = q[edges]
        e = e[(e[:, :, 1].mean(1) > 20) & (e[:, :, 1].mean(1) < 155)]
        along = np.abs(unit_(e[:, 1] - e[:, 0])[:, 1])
        self.assertGreater(np.average(along, weights=np.linalg.norm(e[:, 1] - e[:, 0], axis=1)), 0.98)
        floor = e[(e[:, :, 2] < -1.5).all(1)].reshape(-1, 3)
        self.assertGreater(len(floor), 40)
        self.assertLess(np.ptp(np.percentile(floor[:, 2], [5, 95])), 0.6)

    # (nothing to straighten on a round shape, and nothing is done to it)
    def test_round_shape_is_left_alone(self):
        v, f = sheet(lambda x, y: np.sqrt(np.maximum(150.0**2 - (x - 88) ** 2 - (y - 88) ** 2, 1)))
        v[:, 2] += np.random.default_rng(1).normal(0, 0.08, len(v))
        q, work, edges, report = run(v, f)
        self.assertEqual(report["slopes"], 0)
        self.assertEqual(len(edges), 0)
        self.assertEqual(len(work.f), len(f))
        self.assertLess(np.linalg.norm(q - v, axis=1).max(), 1e-9)

    # (feet are cut into the mesh: no face lost, turned over or left with a gap; corners stay on their first face)
    def test_cut_keeps_the_mesh(self):
        v, f = sheet(step(lambda y: 88 + 1.1 * np.sin(y / 4.0)))
        q, work, edges, report = run(v, f)
        e = np.sort(np.vstack([work.f[:, [0, 1]], work.f[:, [1, 2]], work.f[:, [2, 0]]]), axis=1)
        u, times = np.unique(e, axis=0, return_counts=True)
        self.assertEqual(times.max(), 2)
        self.assertTrue((np.bincount(u[times == 1].ravel())[np.unique(u[times == 1])] == 2).all())  # (one open rim)
        self.assertEqual(len(np.unique(work.f)) - len(u) + len(work.f), 1)
        self.assertTrue(np.allclose(work.bary.sum(2), 1))
        self.assertGreaterEqual(work.bary.min(), -1e-9)
        n = np.cross(q[work.f[:, 1]] - q[work.f[:, 0]], q[work.f[:, 2]] - q[work.f[:, 0]])
        self.assertGreater((n[:, 2] > 0).mean(), 0.999)

    def test_bones_of_a_new_vertex(self):
        j = np.array([[[1, 2, 0, 0], [2, 3, 0, 0], [5, 0, 0, 0]]])
        w = np.array([[[0.5, 0.5, 0, 0], [0.75, 0.25, 0, 0], [1, 0, 0, 0]]])
        jj, ww = seams.bones(j, w, np.array([[0.5, 0.5, 0.0]]))
        got = {int(a): float(b) for a, b in zip(jj[0], ww[0]) if b > 0}
        self.assertEqual(set(got), {1, 2, 3})
        self.assertAlmostEqual(got[2], 0.625)
        self.assertAlmostEqual(sum(got.values()), 1)


if __name__ == "__main__":
    unittest.main()