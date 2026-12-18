extends RefCounted
## Adapt the upper trouser rows under a belt where a short shirt exposes a flank.
const E = preload("sf3d_equip.gd")
const N := 48

static func sector(p: Vector3) -> int:
	return posmod(roundi(atan2(p.x,p.z)*N/TAU),N)

# //#GPT: Use the actual lower edge of the shirt and upper edge of the trousers.
# Measure in the same frame so seams and mirrored vertices get equal offsets.
static func rim(mi: MeshInstance3D, origin: Vector3, span: float, lower: bool) -> PackedFloat32Array:
	var suffix := "_strap" if mi.get_meta("sf3d_kind","")=="belt" else "_plate"
	var heights := PackedFloat32Array()
	heights.resize(N)
	heights.fill(2.0 if lower else -2.0)
	for s in mi.mesh.get_surface_count():
		var mat := mi.mesh.surface_get_material(s)
		if not mat or not mat.resource_name.to_lower().ends_with(suffix): continue
		var arrays := mi.mesh.surface_get_arrays(s)
		var v: PackedVector3Array = arrays[Mesh.ARRAY_VERTEX]
		var used := PackedByteArray()
		used.resize(v.size())
		if arrays[Mesh.ARRAY_INDEX]==null: used.fill(1)
		else:
			for i in arrays[Mesh.ARRAY_INDEX]: used[i]=1
		for i in v.size():
			if not used[i]: continue
			var q := (mi.transform*v[i]-origin)/span
			if q.y<-.42 or q.y>.66: continue
			var j := sector(q)
			heights[j]=minf(heights[j],q.y) if lower else maxf(heights[j],q.y)
	return heights

# //#GPT: Keep a small overlap through torso twist without raising shorts
# to a crop top, affecting a bare waist or stretching the entire trouser leg.
static func adapt(sk: Skeleton3D) -> void:
	var shirt: MeshInstance3D
	var pants: MeshInstance3D
	var belt: MeshInstance3D
	for part in sk.get_children():
		if not part is MeshInstance3D or not part.visible or not part.mesh: continue
		match part.get_meta("sf3d_kind",""):
			"hauberk","cuirass": return
			"belt": belt=part
			"undercloth": shirt=part
			"trousers": pants=part
	if not belt or not shirt or not pants or not pants.mesh is ArrayMesh: return
	var hip := E._bone_named(sk,"hips")
	var l := E._bone_named(sk,"leftupleg")
	var r := E._bone_named(sk,"rightupleg")
	if mini(hip,mini(l,r))<0: return
	var span := sk.get_bone_global_rest(l).origin.distance_to(sk.get_bone_global_rest(r).origin)
	if span<.00001: return
	var origin := sk.get_bone_global_rest(hip).origin
	var low := rim(shirt,origin,span,true)
	var high := rim(pants,origin,span,false)
	var band := rim(belt,origin,span,false)
	var lift := PackedFloat32Array()
	lift.resize(N)
	for j in N:
		var gap := low[j]-high[j]
		if high[j]>-.11 and gap>.012 and gap<.30:
			lift[j]=minf(.26,gap+.083)
	# The belt can sit well above the back of low-rise trousers. Follow
	# its continuous upper rim instead of cutting two separate ears.
	var peak := 0.0
	for d in lift: peak=maxf(peak,d)
	if peak<.11 or band.count(-2.0)>N/3: return
	var ordered := band.duplicate()
	ordered.sort()
	var level := ordered[N/2]
	for j in N:
		if high[j]<-.26 or high[j]>.40 or low[j]>.58 or absf(band[j]-level)>.13: continue
		var target := minf(band[j],level)-.095
		if target>high[j] and target-high[j]<.36 and cos(TAU*j/N)<.55:
			lift[j]=maxf(lift[j],minf(.30,target-high[j]))
	# Carry the rise around the flank. Avoid a notch where the shirt
	# slopes back down and the skin rounds out over the hip.
	var raw := lift.duplicate()
	for j in N:
		for d in range(-5,6):
			lift[j]=maxf(lift[j],raw[posmod(j+d,N)]*(1.0-smoothstep(0.5,5.5,absf(d))))
	for pass_id in 3:
		var old := lift.duplicate()
		for j in N:
			lift[j]=maxf(old[j]*.98,(old[j-1]+old[j]*2+old[(j+1)%N])*.25)
	# //#GPT: Sparse waistband sectors must not produce a step across one
	# triangle. Smooth the support height, retaining the measured rise at the rim.
	var guide := high.duplicate()
	for j in N:
		var window := PackedFloat32Array()
		for k in range(-2,3):
			var value := high[posmod(j+k,N)]
			if value>-.35 and value<.55: window.append(value)
		if window.is_empty(): continue
		window.sort()
		var mid := window[window.size()/2]
		guide[j]=lerpf(mid,clampf(high[j],mid-.05,mid+.05),.45)
	var base := pants.mesh as ArrayMesh
	var out := ArrayMesh.new()
	for b in base.get_blend_shape_count(): out.add_blend_shape(base.get_blend_shape_name(b))
	out.blend_shape_mode=base.blend_shape_mode
	var changed := 0
	var inv := pants.transform.affine_inverse()
	for s in base.get_surface_count():
		var arrays := base.surface_get_arrays(s)
		var v: PackedVector3Array = arrays[Mesh.ARRAY_VERTEX]
		for i in v.size():
			var p := (pants.transform*v[i]-origin)/span
			if p.y< -1.24: continue
			var u := atan2(p.x,p.z)*N/TAU
			var j := posmod(floori(u),N)
			var k := (j+1)%N
			var f := u-floorf(u)
			var top := lerpf(guide[j],guide[k],f)
			# Spread the rise beyond the first two rows and keep the rim seated.
			var rise := clampf((p.y-top+.86)/.86,0.0,1.0)
			var dy := lerpf(lift[j],lift[k],f)*lerpf(rise*rise*(3.0-2.0*rise),rise,.42)
			if dy<.0001: continue
			var radial := Vector3(p.x,0,p.z).normalized()
			p+=Vector3.UP*dy-radial*dy*lerpf(.35,.49,smoothstep(.35,.88,-radial.z))*smoothstep(-.055,.16,p.y+dy)
			v[i]=inv*(origin+p*span)
			changed+=1
		waist_weights(sk,pants,arrays,v,origin,span)
		arrays[Mesh.ARRAY_VERTEX]=v
		out.add_surface_from_arrays(base.surface_get_primitive_type(s),arrays,E._shapes_after(base,s,v),{},base.surface_get_format(s)&Mesh.ARRAY_FLAG_USE_8_BONE_WEIGHTS)
		out.surface_set_material(s,base.surface_get_material(s))
	if changed:
		pants.set_meta("sf3d_press_out",out)
		pants.mesh=out
		tuck(shirt,origin,span,high,lift)
		print("SF3D_WAIST_OVERLAP ",changed)

# //#GPT: Turn the shirt hem inward only below the new trouser rim.
# Leave the exposed shirt and the fitted shoulder seam unchanged.
static func tuck(shirt: MeshInstance3D, origin: Vector3, span: float, high: PackedFloat32Array, lift: PackedFloat32Array) -> void:
	var base := shirt.mesh as ArrayMesh
	if not base: return
	var out := ArrayMesh.new()
	for b in base.get_blend_shape_count(): out.add_blend_shape(base.get_blend_shape_name(b))
	out.blend_shape_mode=base.blend_shape_mode
	var inv := shirt.transform.affine_inverse()
	for s in base.get_surface_count():
		var arrays := base.surface_get_arrays(s)
		var v: PackedVector3Array = arrays[Mesh.ARRAY_VERTEX]
		for i in v.size():
			var p := (shirt.transform*v[i]-origin)/span
			if p.y>.38 or p.y<-.46: continue
			var u := atan2(p.x,p.z)*N/TAU
			var j := posmod(floori(u),N)
			var k := (j+1)%N
			var f := u-floorf(u)
			var rise := lerpf(lift[j],lift[k],f)
			var top := lerpf(high[j],high[k],f)+rise
			var depth := smoothstep(-.02,.16,top-p.y)*smoothstep(.06,.22,rise)
			if top+.19<=p.y: continue
			var radial := Vector3(p.x,0,p.z).normalized()
			# //#GPT: The shirt is cut higher over the sides. Leave enough
			# fabric inside the raised trousers when the hips twist.
			var flank := smoothstep(.20,.42,absf(p.x))
			var overlap := smoothstep(.05,.20,rise)*flank
			var edge := 1.0-smoothstep(top-.06,top+.19,p.y)
			p.y-=.088*overlap*edge
			p-=radial*.092*depth
			v[i]=inv*(origin+p*span)
		arrays[Mesh.ARRAY_VERTEX]=v
		out.add_surface_from_arrays(base.surface_get_primitive_type(s),arrays,E._shapes_after(base,s,v),{},base.surface_get_format(s)&Mesh.ARRAY_FLAG_USE_8_BONE_WEIGHTS)
		out.surface_set_material(s,base.surface_get_material(s))
	shirt.set_meta("sf3d_press_out",out)
	shirt.mesh=out

# //#GPT: The raised waistband still carries thigh weights from the low cut.
# Average only pelvis, spine and thigh influences in a continuous spatial field.
# Sharing cells across the UV split keeps adjacent fabric rings together.
static func waist_weights(sk: Skeleton3D, pants: MeshInstance3D, arrays: Array, v: PackedVector3Array, origin: Vector3, span: float) -> void:
	if not pants.skin or arrays[Mesh.ARRAY_WEIGHTS]==null: return
	var bones: PackedInt32Array = arrays[Mesh.ARRAY_BONES]
	var weights: PackedFloat32Array = arrays[Mesh.ARRAY_WEIGHTS]
	var stride := weights.size()/v.size()
	if stride<4: return
	var binds := PackedInt32Array([-1,-1,-1,-1])
	var slots := [E._bone_named(sk,"hips"),E._bone_named(sk,"spine"),E._bone_named(sk,"leftupleg"),E._bone_named(sk,"rightupleg")]
	if slots.has(-1): return
	for i in pants.skin.get_bind_count():
		var label := pants.skin.get_bind_name(i)
		var id := sk.find_bone(label) if label!="" else pants.skin.get_bind_bone(i)
		var k := slots.find(id)
		if k>=0: binds[k]=i
	if binds.has(-1): return
	var bins := {}
	var active := PackedInt32Array()
	var raw := PackedVector4Array()
	raw.resize(v.size())
	const STEP := .15
	for i in v.size():
		var p := (pants.transform*v[i]-origin)/span
		if p.y<-.92: continue
		var w := Vector4.ZERO
		for j in range(i*stride,(i+1)*stride):
			var k := binds.find(bones[j])
			if k>=0: w[k]+=weights[j]
		var total := w.x+w.y+w.z+w.w
		if total<.94: continue
		active.append(i)
		raw[i]=w/total
		var cell := Vector3i((p/STEP).round())
		bins[cell]=bins.get(cell,Vector4.ZERO)+raw[i]
	for i in active:
		var p := (pants.transform*v[i]-origin)/span
		var fade := smoothstep(-.84,-.35,p.y)
		if fade<=0.0: continue
		var q := p/STEP
		var center := Vector3i(q.round())
		var mean := Vector4.ZERO
		for x in range(-1,2):
			for y in range(-1,2):
				for z in range(-1,2):
					var cell := center+Vector3i(x,y,z)
					if not bins.has(cell): continue
					var influence := maxf(0.0,1.0-q.distance_squared_to(Vector3(cell))/2.25)
					mean+=bins[cell]*influence*influence
		mean/=maxf(.00001,mean.x+mean.y+mean.z+mean.w)
		var w := raw[i].lerp(mean,fade*.92)
		for j in stride:
			bones[i*stride+j]=binds[mini(j,3)]
			weights[i*stride+j]=w[j] if j<4 else 0.0
	arrays[Mesh.ARRAY_BONES]=bones
	arrays[Mesh.ARRAY_WEIGHTS]=weights
