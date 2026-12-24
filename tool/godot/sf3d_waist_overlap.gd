extends RefCounted
## Adapt the upper trouser rows under a belt where a short shirt exposes a flank.
const E = preload("sf3d_equip.gd")
const N := 48

# //#GPT: The rigid chest lifts off the back in a bend. Preserve the underlying
# skin at the flanks and lower back, in the rest frame of the fitted body.
static func protect_lumbar(character: Node, sk: Skeleton3D, body: MeshInstance3D, cut: Dictionary) -> void:
	if not body: return
	var hip := E._bone_named(sk,"hips")
	var spine := E._bone_named(sk,"spine1")
	var left := E._bone_named(sk,"leftupleg")
	var right := E._bone_named(sk,"rightupleg")
	if mini(mini(hip,spine),mini(left,right))<0: return
	var origin := sk.get_bone_global_rest(hip).origin
	var up := sk.get_bone_global_rest(spine).origin-origin
	var across := sk.get_bone_global_rest(left).origin-sk.get_bone_global_rest(right).origin
	var front := across.cross(up).normalized()
	var span := up.length()
	if span<.001 or front.is_zero_approx(): return
	up/=span
	var local := E._relative(character,sk).affine_inverse()*E._relative(character,body)
	var before := cut.size()
	for key in cut.keys():
		var q := (local*(Vector3(key)*.001)-origin)/span
		var h := q.dot(up)
		if h>.25 and h<.86 and q.dot(front)<.20 and (q-up*h).length()<.83:
			cut.erase(key)
	if before!=cut.size(): print("SF3D_LUMBAR preserved ",before-cut.size())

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

# //#GPT: keep a spine-only lower shell over the pelvis during deep forward bends.
# A deep bend otherwise carries even the front rim through the hips and out of the back.
static func seat_cuirass(sk: Skeleton3D, pieces: Array) -> void:
	if pieces.size()!=1:return
	var mi := pieces[0] as MeshInstance3D
	if not mi or not mi.skin or not mi.mesh is ArrayMesh:return
	if not mi.transform.is_equal_approx(Transform3D.IDENTITY):return
	var mat := mi.get_surface_override_material(0) as ShaderMaterial
	if not mat or not mat.shader or not mat.shader.code.contains("void vertex() {"):return
	if mat.shader.code.contains("sf_rim_rest"):return
	var mesh := mi.mesh as ArrayMesh
	if mesh.get_surface_count()!=1 or mesh.get_blend_shape_count()!=0:return
	if mesh.surface_get_primitive_type(0)!=Mesh.PRIMITIVE_TRIANGLES:return
	var material := mesh.surface_get_material(0)
	if material and material.resource_name.to_lower().ends_with("_mail"):return
	var hip := E._bone_named(sk,"hips")
	var spine := E._bone_named(sk,"spine")
	var high := E._bone_named(sk,"spine1")
	if mini(hip,mini(spine,high))<0 or sk.get_bone_parent(spine)!=hip:return
	var origin := sk.get_bone_global_rest(hip).origin
	var span := sk.get_bone_global_rest(spine).origin.y-origin.y
	if span<.001:return
	var box: AABB = mi.transform*mesh.get_aabb()
	var bottom := (box.position.y-origin.y)/span
	if bottom<-.65 or bottom>.35 or box.end.y<origin.y+2.*span:return
	var slots := {}
	for i in mi.skin.get_bind_count():
		var name := mi.skin.get_bind_name(i)
		var bone := sk.find_bone(name) if name!=&"" else mi.skin.get_bind_bone(i)
		slots[bone]=i
	if not slots.has(hip) or not slots.has(spine) or not slots.has(high):return
	var a := mesh.surface_get_arrays(0)
	if a[Mesh.ARRAY_BONES]==null or a[Mesh.ARRAY_WEIGHTS]==null:return
	var verts: PackedVector3Array = a[Mesh.ARRAY_VERTEX]
	var joints: PackedInt32Array = a[Mesh.ARRAY_BONES]
	var weights: PackedFloat32Array = a[Mesh.ARRAY_WEIGHTS]
	var stride := int(joints.size()/verts.size())
	var sectors := {}
	var image := Image.create(256,ceili(verts.size()/256.),false,Image.FORMAT_RGBAF)
	for i in verts.size():
		var v := verts[i]
		var q := (v-origin)/span
		if q.y>=1.48:continue
		var amount := 0.
		for j in stride:
			var k := i*stride+j
			if weights[k]==0.0:continue
			if joints[k]==slots[hip]:return
			if joints[k]==slots[spine] or joints[k]==slots[high]:amount+=weights[k]
		if q.y<.45:
			if amount<.95:return
			sectors[sector(q)]=true
		if amount<.95:continue
		var gain := .88*(1.-smoothstep(-.05,1.48,q.y))
		v.y+=span*.52*smoothstep(-.88,.12,q.z)
		image.set_pixel(i%256,i>>8,Color(v.x,v.y,v.z,gain))
	if sectors.size()<N*.75:return
	var shader := Shader.new()
	shader.code=mat.shader.code.replace("void vertex() {",RIM_PATCH)
	mat.shader=shader
	mat.set_shader_parameter("sf_rim_rest",ImageTexture.create_from_image(image))
	var hip_rest := sk.get_bone_global_rest(hip).affine_inverse()
	var spine_rest := sk.get_bone_global_rest(spine).affine_inverse()
	var update := func():
		var pelvis := sk.get_bone_global_pose(hip)*hip_rest
		var chest := sk.get_bone_global_pose(spine)*spine_rest
		var gain := bend_gain(pelvis,chest)
		mat.set_shader_parameter("sf_rim_gain",gain)
		if gain>0.:mat.set_shader_parameter("sf_rim_hips",pelvis)
	sk.skeleton_updated.connect(update)
	mi.tree_exiting.connect(func():
		if is_instance_valid(sk) and sk.skeleton_updated.is_connected(update):sk.skeleton_updated.disconnect(update)
	,CONNECT_ONE_SHOT)
	update.call()
	print("SF3D_CUIRASS_RIM ",mi.name)

# //#GPT: measure bending relative to the hips, so leaning the entire character has no effect.
static func bend_gain(pelvis:Transform3D,chest:Transform3D) -> float:
	var axis := pelvis.basis.inverse()*chest.basis.y
	return smoothstep(deg_to_rad(43.),deg_to_rad(71.),atan2(axis.z,axis.y))

const RIM_PATCH = """
uniform sampler2D sf_rim_rest : filter_nearest, repeat_disable;
uniform mat4 sf_rim_hips;
uniform float sf_rim_gain = 0.0;
void vertex() {
	if (sf_rim_gain > 0.0) {
		vec4 rim = texelFetch(sf_rim_rest, ivec2(VERTEX_ID%256,VERTEX_ID/256),0);
		VERTEX = mix(VERTEX,(sf_rim_hips*vec4(rim.xyz,1.)).xyz,rim.w*sf_rim_gain);
	}
"""
