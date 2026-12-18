extends RefCounted
## Posed skin under the trouser rise, normalized by hip spacing.
const COLS := 32
const ROWS := 10
const PATCH = """
uniform vec4 sf_rise_radius[80];
float rise_cell(int row, int col) {
	int slot = row*32+(col%32);
	return sf_rise_radius[slot/4][slot%4];
}
// //#GPT: Stop inward pressure at sampled skin. Bound repairs of pre-existing
// penetration to avoid pushing a loose waistband through the outer shirt.
vec3 limit_rise(vec3 before, vec3 fitted) {
	float r = length(fitted.xz);
	if (r<.09 || fitted.y>.14 || fitted.y<-.60) return fitted;
	float a = mod(atan(fitted.z,fitted.x)*5.09295818,32.);
	float h = clamp((.10-fitted.y)/.08,0.,8.999);
	int i = int(a), j = int(h);
	float lo = mix(rise_cell(j,i),rise_cell(j,i+1),fract(a));
	float hi = mix(rise_cell(j+1,i),rise_cell(j+1,i+1),fract(a));
	// Taper the spare clearance near the outer hip where a neighbour
	// can belong to a raised thigh rather than the waist.
	float radius = mix(lo,hi,fract(h));
	if (radius<=0.) return fitted;
	float band = smoothstep(-.14,.015,-fitted.y)*(1.-smoothstep(.38,.60,-fitted.y));
	float room = max(0.,length(before.xz)-r)+.022;
	float allowance = .018*(1.-smoothstep(.46,.56,r));
	float restore = max(0.,radius+allowance-r)*band*smoothstep(.09,.23,r);
	fitted.xz *= 1.+min(room,restore)/r;
	return fitted;
}
"""
var source: Mesh
var binding: Skin
var probes := []
var grid := PackedVector4Array()

# //#GPT: Cache only referenced waist vertices, including the actual bind
# transforms. Discard arms even when they swing across the pelvis.
func rebuild(body: MeshInstance3D, rig: Skeleton3D, origin: Vector3, span: float) -> void:
	source = body.mesh
	binding = body.skin
	probes.clear()
	var lookup := PackedInt32Array()
	for i in binding.get_bind_count():
		var label := binding.get_bind_name(i)
		lookup.append(rig.find_bone(label) if label!=&"" else binding.get_bind_bone(i))
	var seen := {}
	for surface in source.get_surface_count():
		var arrays := source.surface_get_arrays(surface)
		if arrays[Mesh.ARRAY_BONES]==null or arrays[Mesh.ARRAY_WEIGHTS]==null: continue
		var points: PackedVector3Array = arrays[Mesh.ARRAY_VERTEX]
		var ids: PackedInt32Array = arrays[Mesh.ARRAY_BONES]
		var weights: PackedFloat32Array = arrays[Mesh.ARRAY_WEIGHTS]
		if points.is_empty(): continue
		var stride := weights.size()/points.size()
		var used := PackedByteArray()
		used.resize(points.size())
		if arrays[Mesh.ARRAY_INDEX]==null: used.fill(1)
		else:
			for i in arrays[Mesh.ARRAY_INDEX]: used[i]=1
		for i in points.size():
			if not used[i]: continue
			var rest := Vector3.ZERO
			var links := []
			var total := 0.0
			for k in stride:
				var slot := i*stride+k
				var weight := weights[slot]
				if weight<=0.: continue
				var bind := ids[slot]
				var joint := lookup[bind]
				if joint<0 or joint>=rig.get_bone_count(): continue
				var local := binding.get_bind_pose(bind)*points[i]
				rest += (rig.get_bone_global_rest(joint)*local)*weight
				links.append([joint,local,weight])
				total += weight
			var q := (rest-origin)/span
			if absf(total-1.)>.001 or q.y<-.92 or q.y>.30 or Vector2(q.x,q.z).length()>.84: continue
			var key := Vector3i((q*200.).round())
			if seen.has(key): continue
			seen[key]=true
			probes.append(links)
	print("SF3D_RISE_SKIN ",probes.size())

# //#GPT: Bins follow the posed vertices rather than their rest directions.
# Adjacent maxima bridge sparse rows without spanning large cutouts.
func sample(driver, frame: Transform3D) -> PackedVector4Array:
	grid.resize(ROWS*COLS/4)
	grid.fill(Vector4.ZERO)
	var body: MeshInstance3D = driver.contact.skin_body
	if not is_instance_valid(body) or not body.mesh or not body.skin: return grid
	var rig: Skeleton3D = driver.rig
	var span: float = driver.span
	if body.mesh!=source or body.skin!=binding:
		rebuild(body,rig,rig.get_bone_global_rest(driver.hips).origin,span)
	var matrices := {}
	for links in probes:
		var point := Vector3.ZERO
		for link in links:
			var joint: int = link[0]
			if not matrices.has(joint): matrices[joint]=frame*rig.get_bone_global_pose(joint)
			point += (matrices[joint]*link[1])*link[2]
		point /= span
		var row := roundi((.10-point.y)/.08)
		if row<0 or row>=ROWS: continue
		var radius := Vector2(point.x,point.z).length()
		var col := roundi(atan2(point.z,point.x)*COLS/TAU)
		for delta in [0,-1,1,-COLS,COLS]:
			var index := row*COLS+posmod(col+delta,COLS)
			if absi(delta)==COLS: index+=delta
			if index<0 or index>=ROWS*COLS: continue
			var cell := grid[index/4]
			# //#GPT: A neighbour is only a fallback at a sparse cutout.
			var support := radius if delta==0 else radius*.975
			cell[index%4]=maxf(cell[index%4],support)
			grid[index/4]=cell
	return grid
