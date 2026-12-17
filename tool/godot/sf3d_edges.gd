extends RefCounted
## Local relief at overlapping articulated edges, always from original bind positions.
const PAIRS := {"rerebrace":["pauldron","arm","forearm"],"bracer":["glove","forearm","hand"],"codpiece":["cuisse","upleg","leg"]}
var spans := []
var kind := ""
var local: Transform3D
var inverse: Transform3D

# //#GPT: Derive each transition from the neighbouring item's extent on the actual skeleton.
static func prepare(part: MeshInstance3D, rig: Skeleton3D, available: Dictionary, find: Callable):
	var slot: String = part.get_meta("sf3d_kind","")
	if not PAIRS.has(slot): return null
	var spec: Array = PAIRS[slot]
	if not available.has(spec[0]): return null
	var field := new()
	field.kind=slot
	field.local=part.transform
	field.inverse=part.transform.affine_inverse()
	for side in ["left","right"]:
		var a: int = find.call(rig,side+spec[1])
		var b: int = find.call(rig,side+spec[2])
		if a<0 or b<0: continue
		var origin := rig.get_bone_global_rest(a).origin
		var delta := rig.get_bone_global_rest(b).origin-origin
		var size := delta.length()
		if size<0.0001: continue
		var sign_x := signf(origin.x)
		var cover := -INF
		var inner := INF
		for other in available[spec[0]]:
			var base: Mesh = other.mesh
			if other.has_meta("sf3d_clearance_out") and base==other.get_meta("sf3d_clearance_out"): base=other.get_meta("sf3d_clearance_base")
			for s in base.get_surface_count():
				for vert in base.surface_get_arrays(s)[Mesh.ARRAY_VERTEX]:
					var q: Vector3 = other.transform*vert
					if q.x*sign_x<0: continue
					var t := (q-origin).dot(delta)/delta.length_squared()
					if (q-origin-delta*t).length()>size*0.68: continue
					cover=maxf(cover,1.0-t if slot=="bracer" else t)
					if t<0.38 and q.z>origin.z: inner=minf(inner,absf(q.x))
		if slot=="codpiece":
			if cover<0.35 or not is_finite(inner): continue
			var box := part.transform*part.mesh.get_aabb()
			if inner>maxf(absf(box.position.x),absf(box.end.x))+0.03*size: continue
		elif cover<0.05 or cover>0.65: continue
		field.spans.append([origin,delta,cover,sign_x])
	return field if not field.spans.is_empty() else null

# //#GPT: Preserve the outer silhouette and leave the middle of the rigid plate untouched.
func fit(v: Vector3) -> Vector3:
	var p := local*v
	for span in spans:
		if p.x*span[3]<0: continue
		var origin: Vector3 = span[0]
		var delta: Vector3 = span[1]
		var length := delta.length()
		var t := (p-origin).dot(delta)/delta.length_squared()
		var radial := p-origin-t*delta
		var cover: float = span[2]
		if kind=="codpiece":
			# Narrow only below the waistband and follow the anterior face of the thigh.
			var edge := smoothstep(-0.15,0.16,t)
			p.x*=1.0-0.09*edge
			p.z+=length*(0.01+0.064*edge)
		else:
			var wrist := kind=="bracer"
			var u := 1.0-t if wrist else t
			var edge := 1.0-smoothstep(cover-0.06,cover+0.21,u)
			var stop := cover+(-0.027 if wrist else 0.052)
			var shift := minf(0.145 if wrist else 0.21,maxf(0.0,stop-u)*0.78)
			p+=delta*(shift*edge*(-1.0 if wrist else 1.0))-radial*edge*0.13
		return inverse*p
	return v
