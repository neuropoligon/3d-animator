"""Small GLB adapter for indexed Tripo assets. Work on a copy in memory."""

import json, struct, io
import numpy as np
from PIL import Image
from pathlib import Path
from numba import njit


# //#GPT: rasterize UV triangle interiors to sample geometry across texture islands.
@njit(cache=True)
def raster(v, f, uv, h, w):
    out = np.full((h, w, 3), np.nan, np.float32)
    for a, b, c in f:
        x, y = uv[a]
        u, t = uv[b]
        q, r = uv[c]
        den = (u - x) * (r - y) - (q - x) * (t - y)
        if abs(den) < 1e-8:
            continue
        for j in range(max(0, int(min(y, t, r))), min(h, int(max(y, t, r)) + 1)):
            for i in range(max(0, int(min(x, u, q))), min(w, int(max(x, u, q)) + 1)):
                s = ((i - x) * (r - y) - (j - y) * (q - x)) / den
                l = ((j - y) * (u - x) - (i - x) * (t - y)) / den
                if s >= 0 and l >= 0 and s + l <= 1:
                    for k in range(3):
                        out[j, i, k] = v[a, k] * (1 - s - l) + v[b, k] * s + v[c, k] * l
    return out


class Asset:
    # //#GPT: preserve the original rig, index buffers, UV and skin attributes.
    def __init__(self, path):
        raw = Path(path).read_bytes()
        n = struct.unpack_from("<I", raw, 12)[0]
        self.g = g = json.loads(raw[20 : 20 + n])
        self.data = bytearray(raw[28 + n :])
        # (Tripo names extensions it does not use, and those of a material's glass and shine: the mesh reads the same without)
        if not g.get("extensionsRequired") and all(e.startswith("KHR_materials_") or e == "FB_ngon_encoding" for e in g.get("extensionsUsed", [])):
            g.pop("extensionsUsed", None)
            for m in g.get("materials", []):
                m.pop("extensions", None)
        if g.get("extensionsUsed") or len(g.get("buffers", [])) != 1 or "uri" in g["buffers"][0]:
            raise ValueError("unsupported GLB layout")
        if any("targets" in p or p.get("mode", 4) != 4 for m in g["meshes"] for p in m["primitives"]):
            raise ValueError("unsupported vertex attributes")
        if len(g["meshes"]) > 4:
            raise ValueError("Too many meshes")
        assert len(g["materials"]) == 1 and all(len(m["primitives"]) == 1 for m in g["meshes"])
        mat = g["materials"][0]
        p = mat["pbrMetallicRoughness"]
        self.imgs = [
            g["images"][g["textures"][i["index"]]["source"]]
            for i in [p["baseColorTexture"], p.get("metallicRoughnessTexture"), mat["normalTexture"]]
            if i is not None
        ]

        def read(im):
            b = g["bufferViews"][im["bufferView"]]
            o = b.get("byteOffset", 0)
            image = Image.open(io.BytesIO(self.data[o : o + b["byteLength"]]))
            if max(image.size) > 4096 or image.mode not in ("RGB", "RGBA", "L"):
                raise ValueError("unsupported texture")
            if image.mode == "RGBA" and image.getextrema()[3][0] < 255:
                raise ValueError("alpha channel")
            return np.array(image.convert("RGB"))

        self.maps = list(map(read, self.imgs))
        # //#GPT: preserve constant glTF factors when an asset has no packed MR image.
        self.constant_mr = "metallicRoughnessTexture" not in p
        if self.constant_mr:
            tmp = np.empty_like(self.maps[0])
            tmp[:] = [255, round(255 * p.get("roughnessFactor", 1)), round(255 * p.get("metallicFactor", 1))]
            self.maps.insert(1, tmp)
        assert len({i.shape for i in self.maps}) == 1
        self.parts = []
        for m in g["meshes"]:
            prim = m["primitives"][0]
            att = prim["attributes"]
            # //#GPT: regenerate tangents at load time after vertex changes.
            att.pop("TANGENT", None)
            if set(att) not in (
                {"POSITION", "NORMAL", "TEXCOORD_0"},
                {"POSITION", "NORMAL", "TEXCOORD_0", "WEIGHTS_0", "JOINTS_0"},
            ):
                raise ValueError("unsupported vertex layout")
            points = self.arr(att["POSITION"])
            indices = self.arr(prim["indices"])
            uv = self.arr(att["TEXCOORD_0"])
            if not (
                indices.shape[1] == 1
                and indices.dtype.kind == "u"
                and indices.size % 3 == 0
                and indices.max() < len(points)
                and points.dtype.kind == "f"
                and points.shape == (len(uv), 3)
                and uv.shape[1] == 2
                and self.arr(att["NORMAL"]).shape == points.shape
                and np.isfinite(points).all()
                and np.isfinite(uv).all()
                and uv.min() >= -0.001
                and uv.max() <= 1.001
            ):
                raise ValueError("invalid mesh")
            self.parts.append(
                (
                    att,
                    self.arr(att["POSITION"]),
                    self.arr(prim["indices"]).reshape(-1, 3),
                    self.arr(att["TEXCOORD_0"]),
                )
            )

    def arr(self, i):
        a = self.g["accessors"][i]
        b = self.g["bufferViews"][a["bufferView"]]
        assert "byteStride" not in b and "sparse" not in a
        return np.frombuffer(
            self.data,
            {5121: "u1", 5123: "<u2", 5125: "<u4", 5126: "<f4"}[a["componentType"]],
            count=a["count"] * {"VEC4": 4, "VEC3": 3, "VEC2": 2, "SCALAR": 1}[a["type"]],
            offset=b.get("byteOffset", 0) + a.get("byteOffset", 0),
        ).reshape(a["count"], -1)

    def save(self, path):
        # //#GPT: compact unused image buffers in this simple indexed Tripo format.
        assert not self.g.get("extensionsUsed") and len(self.g["images"]) == len(self.imgs)
        used = sorted({a["bufferView"] for a in self.g["accessors"]})
        blob = b""
        views = []
        for i in used:
            b = self.g["bufferViews"][i].copy()
            start = b.get("byteOffset", 0)
            b["byteOffset"] = len(blob)
            blob += bytes(self.data[start : start + b["byteLength"]])
            blob += b"\0" * (-len(blob) % 4)
            views.append(b)
        for a in self.g["accessors"]:
            a["bufferView"] = used.index(a["bufferView"])
        self.g["bufferViews"] = views
        for im, arr in zip(self.imgs, self.maps[::2] if self.constant_mr else self.maps, strict=True):
            buf = io.BytesIO()
            Image.fromarray(arr).save(buf, format="PNG")
            png = buf.getvalue()
            im.update(mimeType="image/png", bufferView=len(self.g["bufferViews"]))
            self.g["bufferViews"].append(dict(buffer=0, byteOffset=len(blob), byteLength=len(png)))
            blob += png + b"\0" * (-len(png) % 4)
        self.g["buffers"][0]["byteLength"] = len(blob)
        j = json.dumps(self.g, separators=(",", ":")).encode()
        j += b" " * (-len(j) % 4)
        Path(path).write_bytes(
            struct.pack("<4s4I", b"glTF", 2, len(j) + len(blob) + 28, len(j), 0x4E4F534A)
            + j
            + struct.pack("<II", len(blob), 0x4E4942)
            + blob
        )
