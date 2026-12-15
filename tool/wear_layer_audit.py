"""Read-only inventory of wardrobe layers and GLB material labels."""
import argparse
from collections import Counter
import json
from pathlib import Path
import struct

import wear_files as wf


# //#GPT: inspect just the JSON chunk, even for large textured exports.
def materials(path):
    with path.open("rb") as stream:
        magic, version, total, size, kind = struct.unpack("<4sIII4s", stream.read(20))
        if (magic, version, kind) != (b"glTF", 2, b"JSON") or not 0 < size <= total - 20:
            raise ValueError("Invalid GLB header")
        doc = json.loads(stream.read(size))
    names = [m.get("name") or "(unnamed)" for m in doc.get("materials", [])]
    return sorted({names[p["material"]] if "material" in p else "(default)"
                   for mesh in doc["meshes"] for p in mesh["primitives"]})


# //#GPT: keep incomplete pairs in the report instead of silently reducing coverage.
def inventory(root):
    rows, errors = [], []
    for fit in sorted(root.rglob("*.fit.json")):
        path = fit.with_name(fit.name[:-9] + ".glb")
        name = path.relative_to(root).as_posix()
        try:
            data = json.loads(fit.read_bytes())
            kind = wf.fitted_kind(path)
            rows.append(dict(file=name, kind=kind, procedural=bool(data.get("procedural")),
                             layer=wf.layer_value(path), override=wf.layer_of(fit),
                             mask=path.with_suffix(".mask.json").is_file(),
                             materials=materials(path)))
        except (ValueError, KeyError, TypeError, IndexError, AttributeError, OSError, struct.error) as exc:
            errors.append(dict(file=name, error=str(exc)))
    return dict(items=rows, errors=errors,
                procedural=dict(Counter(r["kind"] for r in rows if r["procedural"])),
                kinds=dict(Counter(r["kind"] for r in rows)))


# //#GPT: keep the detailed inventory outside the source assets.
def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("report", type=Path)
    args = parser.parse_args()
    if not args.root.is_dir() or args.report.suffix != ".json" or args.report.name.endswith((".fit.json", ".mask.json")):
        parser.error("Provide an existing export directory and a separate JSON report")
    report = inventory(args.root)
    args.report.write_bytes(json.dumps(report, ensure_ascii=False, indent=2).encode())
    print(len(report["items"]), "items,", len(report["errors"]), "errors", report["procedural"])
    return int(bool(report["errors"]) or not report["items"])


if __name__ == "__main__":
    raise SystemExit(main())
