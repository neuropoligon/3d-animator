"""Build the portable Godot aim demo from the matching six IK exports and a walking opponent."""
import argparse
from pathlib import Path
from zipfile import ZIP_STORED, ZipFile


# //#GPT: reuse the same GLB loader as the two-hand export. Keep the models external to Git.
def package(directory: Path, opponent: Path, output: Path) -> None:
    base = Path(__file__).parent
    template = base / "runtime_aim"
    files = {name: template / name for name in (
        "aim.tscn", "aim_pair.gd", "runtime_aim.gd", "demo.gd", "stage.gd",
        "ui.json", "check_aim.gd", "README.md",
    )}
    files["project.godot"] = template / "project.godot.in"
    files["load_two_hand.gd"] = base / "load_two_hand.gd"
    for body in ("lean_175", "strong_200", "giant_300"):
        for weapon in ("spear", "bow"):
            name = f"{body}_{weapon}_ik.glb"
            files["models/" + name] = directory / name
    files["models/opponent.glb"] = opponent
    for path in files.values():
        if not path.is_file():
            raise FileNotFoundError(path)
    with ZipFile(output, "x", ZIP_STORED) as bundle:
        bundle.writestr("models/.gdignore", "")
        for name, path in files.items():
            bundle.write(path, name)
    with ZipFile(output) as bundle:
        if bad := bundle.testzip():
            raise ValueError(f"Bad entry: {bad}")
    print(f"Godot aim demo ready: {output}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("opponent", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    package(args.directory, args.opponent, args.output)
