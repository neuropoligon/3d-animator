"""Build the portable five-form Godot lab from clone2_torso and clone2_live."""

from argparse import ArgumentParser
from pathlib import Path
import os, shutil, subprocess, sys
from zipfile import ZipFile, ZIP_DEFLATED


# //#GPT: package only freshly generated assets. Never overwrite another editor's running demo.
def build():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("results", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    src = Path(__file__).resolve().parent
    dest = args.output.resolve()
    data = args.results.resolve()
    archive = dest.with_suffix(".zip")
    if dest.exists() or archive.exists():
        raise FileExistsError("Choose an unused output name")
    env = dict(
        os.environ,
        SF3D_ANCHORS=str(data / "clone2_torso"),
        SF3D_FILTERS=str(data / "clone2_live"),
        SF3D_DEST=str(dest),
        OPENBLAS_NUM_THREADS="1",
        OMP_NUM_THREADS="1",
    )
    (dest / "models").mkdir(parents=True)
    (dest / "models" / ".gdignore").touch()
    for name in ("motion", "pack", "ground", "sole_test"):
        subprocess.run([sys.executable, "-B", str(src / (name + ".py"))], env=env, check=True)
    for file in (src.parent / "anchor_lab").iterdir():
        if file.is_file() and file.suffix in (
            ".in",
            ".md",
            ".cmd",
            ".gd",
            ".gdshader",
            ".tscn",
            ".json",
        ):
            shutil.copyfile(file, dest / file.name.removesuffix(".in"))
    with ZipFile(archive, "x", compression=ZIP_DEFLATED, compresslevel=2) as z:
        for path in dest.rglob("*"):
            if path.is_file():
                z.write(path, path.relative_to(dest))
    with ZipFile(archive) as z:
        assert z.testzip() is None
    print("GODOT_LAB_READY", archive)


if __name__ == "__main__":
    build()
