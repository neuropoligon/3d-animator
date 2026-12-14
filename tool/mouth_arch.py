"""Last resort for automatic dental placement. Runs in Blender."""
import math
from mathutils import Matrix, Vector


# //#GPT: lift posterior teeth as one rigid arch around the incisor edge, keeping the gum attached.
def fit_upper(parts, width, hits, posed, shift, scan, snapshot, restore, check):
    if not hits or not all(o.name.startswith(("Teeth_Upper", "Gum_Upper")) for o, *_ in hits):
        return hits
    teeth = next((o for o in parts if o.name.startswith("Teeth_Upper")), None)
    if teeth is None or not teeth.data.vertices:
        return hits
    points = posed(teeth, "Basis")
    front = min(p.y for p in points)
    pivot = Vector((0, front, min(p.z for p in points if p.y < front + .03 * width)))
    if any(p.y < front + .06 * width for _, _, _, p, _, _ in hits):
        return hits
    initial = snapshot()
    affected = sorted({key for *_, key in hits})
    for angle in (2, 4, 6, 8):
        rot = Matrix.Rotation(math.radians(angle), 3, "X")
        for obj in parts:
            if obj.name.startswith(("Teeth_Upper", "Gum_Upper")):
                offsets = [rot @ (p - pivot) - (p - pivot) for p in posed(obj, "Basis")]
                shift(obj, offsets.__getitem__)
        # Reject a new collision anywhere, including in the closed mouth.
        if not scan(affected) and not scan():
            check["upper_pitch_deg"] = angle
            check["before_pitch"] = len(hits)
            print("SF3D_UPPER_ARCH", angle, len(hits), flush=True)
            return []
        restore(initial)
    return hits

# //#GPT: allow one sub-percent correction for shallow contacts at the front of the automatic arch.
def settle_front(parts, width, hits, shift, scan, snapshot, restore, check):
    if not hits or not all(o.name.startswith("Teeth_Upper") and dep < .008*width
                           for o, _, dep, *_ in hits):
        return hits
    initial = snapshot()
    for obj in parts:
        if obj.name.startswith(("Teeth_Upper","Gum_Upper")):
            shift(obj, lambda _: Vector((0, .009*width, 0)))
    if scan():
        restore(initial)
        return hits
    check["front_clearance"] = .009
    return []
