"""Conservative motion correction using per-pose visibility of the original masked body."""

from collections import Counter, defaultdict


# //#GPT: score all connected openings touching the cut, ignoring isolated hits.
def openings(points, neighbors, rim):
    pending = set(points)
    patches = []
    while pending:
        group = [pending.pop()]
        for key in group:
            for other in neighbors[key]:
                if other in pending:
                    pending.remove(other)
                    group.append(other)
        if len(group) >= 4 and not rim.isdisjoint(group):
            patches.append(group)
    return sorted(patches, key=lambda g: (-len(g), min(g)))


# //#GPT: remove only cut-edge keys that repeatedly expose skin and never expose a backed face.
def propose(samples, neighbors, rim, poses, blocked, fixed, size):
    votes = Counter()
    for points in poses:
        for patch in openings(points, neighbors, rim):
            votes.update(patch)
    if not votes:
        return set()
    affected = defaultdict(set)
    for face, (_, _, corners) in samples.items():
        for keys in corners:
            if len(keys) == 1:
                affected[keys[0]].add(face)
    eligible = {}
    for key, faces in affected.items():
        if key in fixed or faces.intersection(blocked):
            continue
        score = sum(votes[f] for f in faces)
        if max(votes[f] for f in faces) >= 2:
            eligible[key] = score
    restored = set()
    frontier = set(rim)
    # Grow inward only from the original rim. Never punch a new island into the mask.
    for _ in range(5):
        candidates = sorted((k for k in eligible if affected[k] & frontier), key=lambda k: (-eligible[k], k))
        next_ring = set()
        for k in candidates:
            if len(restored) >= size // 10:
                return restored
            restored.add(k)
            del eligible[k]
            for f in affected[k]:
                next_ring.update(neighbors[f])
        frontier = next_ring
    return restored


# //#GPT: re-evaluate the exact Godot vertex lookup, including neighbouring millimetre keys.
def verify(samples, neighbors, rim, poses, restored, blocked):
    removed = {f for f, (_, _, corners) in samples.items() if any(restored.issuperset(c) for c in corners)}
    kept = set(samples) - removed
    boundary = (rim | {n for f in removed for n in neighbors[f]}) & kept
    before = [openings(points, neighbors, rim) for points in poses]
    after = [openings(points & kept, neighbors, boundary) for points in poses]

    def area(groups):
        return sum(map(len, groups))

    accepted = bool(removed) and not removed.intersection(blocked) and bool(kept)
    accepted &= all(
        area(b) <= area(a) and len(next(iter(b), [])) <= len(next(iter(a), [])) for a, b in zip(before, after)
    )
    accepted &= sum(map(area, after)) < sum(map(area, before))
    return accepted, removed, before, after
