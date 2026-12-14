extends RefCounted
## Preview only. Cover the cut with three rings of fabric, keeping the body's exact skin weights at the seam.
const RINGS := 3
const Equip = preload("res://sf3d_equip.gd")

# //#GPT: give the overlapping waist edges a common falloff, preserving the rest of the cuirass.
static func fit_mail(mi: MeshInstance3D, sk: Skeleton3D) -> void:
	if mi.get_meta("sf3d_kind", "") != "cuirass" or mi.mesh == null or mi.mesh.get_blend_shape_count():
		return
	var hips := Equip._bone_named(sk, "hips")
	var left := Equip._bone_named(sk, "leftupleg")
	var right := Equip._bone_named(sk, "rightupleg")
	if hips < 0 or left < 0 or right < 0:
		return
	var names := PackedStringArray([sk.get_bone_name(hips), sk.get_bone_name(left), sk.get_bone_name(right)])
	var centre := sk.get_bone_global_rest(hips).origin
	var across := sk.get_bone_global_rest(left).origin - sk.get_bone_global_rest(right).origin
	var h := Equip._height(sk)
	var tr := Equip._relative(sk, mi)
	var inv := tr.affine_inverse()
	var src := mi.mesh
	var mail_low := INF
	var mail_high := -INF
	var edge := INF
	for s in src.get_surface_count():
		var material := src.surface_get_material(s)
		if material and material.resource_name.to_lower().ends_with("_mail"):
			var points: PackedVector3Array = src.surface_get_arrays(s)[Mesh.ARRAY_VERTEX]
			for point in points:
				var y := (tr * point).y
				mail_low = minf(mail_low, y)
				mail_high = maxf(mail_high, y)
		elif material and material.resource_name.to_lower().ends_with("_plate"):
			var plate: PackedVector3Array = src.surface_get_arrays(s)[Mesh.ARRAY_VERTEX]
			for point in plate:
				edge = minf(edge, (tr * point).y)
	if not is_finite(mail_low) or h <= 0.0:
		return
	# Only a plate ending inside the mail panel near the hips shares its motion.
	var linked := mail_low < edge and edge < mail_high and absf(edge - centre.y) < h * 0.10
	var dst := ArrayMesh.new()
	var count := 0
	for s in src.get_surface_count():
		var a := src.surface_get_arrays(s)
		var mat := src.surface_get_material(s)
		var tag := mat.resource_name.to_lower().get_slice("_", mat.resource_name.count("_")) if mat else ""
		if (tag == "mail" or (linked and tag in ["plate", "strap", "detail"])) and a[Mesh.ARRAY_WEIGHTS] != null:
			var verts: PackedVector3Array = a[Mesh.ARRAY_VERTEX]
			var moved := PackedByteArray()
			moved.resize(verts.size())
			for i in verts.size():
				var p := tr * verts[i]
				var d := p - centre
				var f := 1.0 - smoothstep(-0.02, 0.075, d.y / h)
				f *= smoothstep(-0.14, -0.06, d.y / h)
				if f < 0.001:
					continue
				var side := smoothstep(-0.03, 0.03, d.dot(across.normalized()) / h)
				var thigh := 0.50
				if linked:
					thigh += 0.22 * smoothstep(0.0, 0.055, d.z / h)
				var w := PackedFloat32Array([1.0-thigh, thigh*side, thigh*(1.0-side)])
				if Equip._blend_weights(sk, mi, a, i, [names, w], f):
					verts[i] = inv * (p + Vector3(d.x, 0, d.z).normalized() * (h * 0.009 * f))
					moved[i] = 1
					count += 1
			a[Mesh.ARRAY_VERTEX] = verts
			if a[Mesh.ARRAY_NORMAL] != null:
				a[Mesh.ARRAY_NORMAL] = Equip._normals_near(a, moved)
		dst.add_surface_from_arrays(src.surface_get_primitive_type(s), a, [], {},
			src.surface_get_format(s) & Mesh.ARRAY_FLAG_USE_8_BONE_WEIGHTS)
		dst.surface_set_material(s, mat)
	if count and dst.get_surface_count() == src.get_surface_count():
		print("SF3D_MAIL_FIT ", count, " coupled waist ", linked)
		mi.mesh = dst

# //#GPT: also seed lining where two hidden masks meet, even without any exposed skin edge.
static func append_band(mesh: ArrayMesh, surface: int, original: PackedInt32Array, eligible: PackedByteArray) -> void:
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
		if eligible[a] and eligible[b] and eligible[c]:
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
	for ring in range(1, RINGS + 1):
		var next := {}
		var pending := PackedInt32Array()
		for t in cut:
			var a := original[t]
			var b := original[t+1]
			var c := original[t+2]
			if not (rim.has(verts[a]) or rim.has(verts[b]) or rim.has(verts[c])):
				pending.append(t)
				continue
			for i in [a,b,c]:
				band.append(i)
				next[verts[i]] = ring
		rim.merge(next)
		cut = pending
	if band.is_empty():
		return
	var shapes := mesh.surface_get_blend_shape_arrays(surface)
	var scale := mesh.get_aabb().size.y * 0.002
	var basis := verts.duplicate()
	for i in verts.size():
		var ring := int(rim.get(basis[i], 0))
		if ring == 0:
			continue
		var delta := -normals[i] * scale * ring
		verts[i] += delta
		if mesh.blend_shape_mode == Mesh.BLEND_SHAPE_MODE_NORMALIZED:
			for shape in shapes:
				shape[Mesh.ARRAY_VERTEX][i] += delta
	arrays[Mesh.ARRAY_VERTEX] = verts
	arrays[Mesh.ARRAY_INDEX] = band
	var mat := StandardMaterial3D.new()
	mat.albedo_color = Color(0.115, 0.09, 0.075)
	mat.roughness = 0.95
	mat.cull_mode = BaseMaterial3D.CULL_DISABLED
	var index := mesh.get_surface_count()
	mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays, shapes, {},
		mesh.surface_get_format(surface) & Mesh.ARRAY_FLAG_USE_8_BONE_WEIGHTS)
	if mesh.get_surface_count() > index:
		mesh.surface_set_material(index, mat)
		mesh.surface_set_name(index, "SF3D_Lining")
