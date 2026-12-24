"""Publish the separately validated motion mask without changing the saved equipment."""

import json
import shutil


def read(path):
    return json.loads(path.read_bytes())


# //#GPT: promote a verified subset only after checking that offsets and unaffected keys are unchanged.
def apply_correction(folder, stats, report):
    info = report.get("correction")
    if not info:
        return
    summary = {k: info[k] for k in ("before", "after", "restored", "facesBefore", "facesAfter")}
    if info["restored"]:
        target = folder / "result.mask.json"
        candidate = folder / "candidate.mask.json"
        keys = {tuple(k) for k in info["keys"]}
        rows = read(target)
        revised = read(candidate)
        expected = [r for r in rows if len(r) != 3 or tuple(r) not in keys]
        if (
            len(keys) != info["restored"]
            or not keys.issubset({tuple(r) for r in rows})
            or revised != expected
            or not revised
            or info["facesAfter"] >= info["facesBefore"]
            or info["after"] > info["before"]
            or info["after"] != report["flagged"]
        ):
            raise ValueError("Invalid motion mask")
        original = (
            {tuple(r) for r in read(folder / "source.mask.json") if len(r) == 3}
            if (folder / "source.mask.json").is_file()
            else set()
        )
        final = {tuple(r) for r in revised if len(r) == 3}
        shutil.copyfile(target, folder / "rest.mask.json")
        mask_stats = stats["maskStats"]
        candidate.replace(target)
        mask_stats.update(after=len(final), restored=len(original - final), added=len(final - original))
    stats["correction"] = summary
