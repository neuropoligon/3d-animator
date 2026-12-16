extends RefCounted
## Preview only. Cover the cut with three rings of fabric, keeping the body's exact skin weights at the seam.
const RINGS := 3
const ARMHOLE_RINGS := 10
# //#GPT: gather the same source vertices for every channel, including four/eight skin weights and shape tangents.
static func compact(arrays: Array, ids: PackedInt32Array, count: int) -> void:
	for attr in Mesh.ARRAY_INDEX:
		var src = arrays[attr]
		if src == null or src.is_empty():
			continue
		var stride := int(src.size() / count)
		var dst = src.slice(0, 0)
		dst.resize(ids.size() * stride)
		if stride == 1:
			for i in ids.size():
				dst[i] = src[ids[i]]
		else:
			for i in ids.size():
				var offset := ids[i] * stride
				for j in stride:
					dst[i * stride + j] = src[offset + j]
		arrays[attr] = dst

# //#GPT: Follow actual cuts. Leave bridges between modules intact and deepen flexible cuffs.
static func append_band(mesh: ArrayMesh, surface: int, original: PackedInt32Array, eligible: PackedByteArray, removed: PackedByteArray) -> void:
	var arrays := mesh.surface_get_arrays(surface)
	if arrays[Mesh.ARRAY_NORMAL] == null or mesh.get_surface_count() >= 256:
		return
	var verts: PackedVector3Array = arrays[Mesh.ARRAY_VERTEX]
	var normals: PackedVector3Array = arrays[Mesh.ARRAY_NORMAL]
	var rim := {}
	var cut := PackedInt32Array()
	for t in range(0, original.size(), 3):
		var a := original[t]
		var b := original[t+1]
		var c := original[t+2]
		if removed[t/3] and eligible[a] and eligible[b] and eligible[c]:
			cut.append(t)
			# Bits 2 and 4 identify a boot/greave contact across or inside a triangle.
			if ((eligible[a] | eligible[b] | eligible[c]) & 6) == 6:
				for i in [a,b,c]:
					if (eligible[i] & 6) != 0 and not rim.has(verts[i]):
						rim[verts[i]] = 1
		elif eligible[a] or eligible[b] or eligible[c]:
			for i in [a,b,c]:
				if eligible[i]:
					rim[verts[i]] = 0
	if cut.is_empty() or rim.is_empty():
		return
	var band := PackedInt32Array()
	var sleeves := PackedInt32Array()
	for ring in range(1, ARMHOLE_RINGS + 1):
		var next := {}
		var pending := PackedInt32Array()
		for t in cut:
			var a := original[t]
			var b := original[t+1]
			var c := original[t+2]
			var flags := eligible[a] | eligible[b] | eligible[c]
			var limit := ARMHOLE_RINGS if flags & 8 else (6 if flags & 16 else RINGS)
			if ring > limit:
				continue
			if not (rim.has(verts[a]) or rim.has(verts[b]) or rim.has(verts[c])):
				pending.append(t)
				continue
			var sleeve := (flags & (8 | 16)) != 0
			for i in [a,b,c]:
				if sleeve:
					sleeves.append(i)
				else:
					band.append(i)
				next[verts[i]] = ring
		rim.merge(next)
		cut = pending
	if not band.is_empty():
		add_fabric(mesh,surface,arrays,band,rim,false)
	if not sleeves.is_empty():
		add_fabric(mesh,surface,mesh.surface_get_arrays(surface),sleeves,rim,true)


# //#GPT: Match exposed cuff and armhole edges to the source texture, darkening toward the inside.
static func add_fabric(mesh: ArrayMesh, surface: int, arrays: Array, band: PackedInt32Array, rim: Dictionary, sleeve: bool) -> void:
	var verts: PackedVector3Array = arrays[Mesh.ARRAY_VERTEX]
	var normals: PackedVector3Array = arrays[Mesh.ARRAY_NORMAL]
	var source := verts
	var shapes := mesh.surface_get_blend_shape_arrays(surface)
	var scale := mesh.get_aabb().size.y * 0.002
	var ids := PackedInt32Array()
	var remap := {}
	for k in band.size():
		var vertex := band[k]
		if not remap.has(vertex):
			remap[vertex] = ids.size()
			ids.append(vertex)
		band[k] = remap[vertex]
	var count := verts.size()
	compact(arrays, ids, count)
	for shape in shapes:
		compact(shape, ids, count)
	verts = arrays[Mesh.ARRAY_VERTEX]
	normals = arrays[Mesh.ARRAY_NORMAL]
	for i in verts.size():
		var ring := int(rim.get(verts[i], 0))
		if ring == 0:
			continue
		var delta := -normals[i] * scale * minf(ring, RINGS)
		verts[i] += delta
		if mesh.blend_shape_mode == Mesh.BLEND_SHAPE_MODE_NORMALIZED:
			for shape in shapes:
				shape[Mesh.ARRAY_VERTEX][i] += delta
	arrays[Mesh.ARRAY_VERTEX] = verts
	arrays[Mesh.ARRAY_INDEX] = band
	var mat := StandardMaterial3D.new()
	mat.albedo_color = Color(0.115, 0.09, 0.075)
	var base := mesh.surface_get_material(surface) as StandardMaterial3D
	if sleeve and base and arrays[Mesh.ARRAY_COLOR] == null:
		# Fade into the existing rim using the same UVs as the body at the shared edge.
		mat = base.duplicate()
		mat.vertex_color_use_as_albedo = true
		var tint := PackedColorArray()
		tint.resize(ids.size())
		for i in ids.size():
			var ring := int(rim.get(source[ids[i]],0))
			var light := lerpf(1.0,0.07,smoothstep(1.0,5.0,float(ring)))
			tint[i] = Color(light,light,light)
		arrays[Mesh.ARRAY_COLOR] = tint
	mat.roughness = 0.95
	mat.cull_mode = BaseMaterial3D.CULL_DISABLED
	var index := mesh.get_surface_count()
	mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays, shapes, {},
		mesh.surface_get_format(surface) & Mesh.ARRAY_FLAG_USE_8_BONE_WEIGHTS)
	if mesh.get_surface_count() > index:
		mesh.surface_set_material(index, mat)
		mesh.surface_set_name(index, "SF3D_Lining")
