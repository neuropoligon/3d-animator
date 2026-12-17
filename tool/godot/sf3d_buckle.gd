extends Node
## Measure the posed front of the lower garment against a rigid buckle.
## Keep skinning and visibility on the original meshes. The shader receives only the local correction.
const E = preload("res://sf3d_equip.gd")
const PATCH = """
uniform vec4 buckle_centre;
uniform vec4 buckle_axis;
uniform vec4 buckle_shift;
void fit_buckle(inout vec3 p) {
	if (buckle_shift.w <= 0.0) return;
	vec3 d = p - buckle_centre.xyz;
	float x = abs(dot(d,buckle_axis.xyz));
	float fade = 1.0-smoothstep(buckle_axis.w,buckle_axis.w+buckle_centre.w,x);
	float r = length(d);
	p += buckle_shift.xyz * fade * (1.0-smoothstep(buckle_shift.w,1.55*buckle_shift.w,r));
}
"""

var band := preload("res://sf3d_band.gd").new()
var animation: AnimationPlayer
var rig: Skeleton3D
var belt: MeshInstance3D
var materials := []
var sources := []
var anchor := []
var mm := 0.0
var frame := Transform3D.IDENTITY
var half := Vector3.ZERO
var cache_id := 0
var bones := {}
var legs := []
var hips := -1

# //#GPT: Isolate per-belt shader state. The scan passes copy these uniforms too.
static func install(mi: MeshInstance3D, sk: Skeleton3D, player: AnimationPlayer = null) -> void:
	if not (mi.has_meta("sf3d_buckle") or mi.get_meta("sf3d_band_tags",false)) or not mi.skin or mi.has_meta("sf3d_buckle_driver"): return
	var driver := new()
	driver.animation = player
	driver.belt = mi
	driver.rig = sk
	driver.hips = E._bone_named(sk,"hips")
	for side in ["left","right"]:
		var thigh := E._bone_named(sk,side+"upleg")
		var knee := E._bone_named(sk,side+"leg")
		if thigh >= 0 and knee >= 0:
			var rest := sk.get_bone_global_rest(knee).origin-sk.get_bone_global_rest(thigh).origin
			driver.legs.append([thigh,knee,atan2(rest.z,-rest.y)])
	for s in mi.mesh.get_surface_count():
		var mat := mi.get_surface_override_material(s) as ShaderMaterial
		if not mat or not mat.shader: continue
		var key := "void vertex() {"
		if not mat.shader.code.contains(key): continue
		var shader := Shader.new()
		shader.code = mat.shader.code.replace(key,PATCH + driver.band.PATCH + driver.band.pouch.PATCH + key + "\n swing_pouch(VERTEX,NORMAL,TANGENT,UV2); fit_buckle(VERTEX); fit_band(VERTEX,UV2);")
		mat.shader = shader
		driver.materials.append(mat)
	if driver.materials.is_empty():
		driver.free()
		return
	mi.add_child(driver)
	mi.set_meta("sf3d_buckle_driver",driver)
	sk.skeleton_updated.connect(driver.drive)
	mi.visibility_changed.connect(driver.drive)
	driver.drive()

# //#GPT: Resolve the actual skin palette, including named binds and up to eight weights.
func binding(mi: MeshInstance3D, arrays: Array, index: int) -> Array:
	var bones = arrays[Mesh.ARRAY_BONES]
	var weights = arrays[Mesh.ARRAY_WEIGHTS]
	var result := []
	if bones == null or weights == null or not mi.skin: return result
	var stride := int(bones.size()/arrays[Mesh.ARRAY_VERTEX].size())
	for j in stride:
		var k := index*stride+j
		if weights[k] <= 0.0001: continue
		var b: int = bones[k]
		if b >= mi.skin.get_bind_count(): continue
		var bind_name := mi.skin.get_bind_name(b)
		var id := rig.find_bone(bind_name) if bind_name != &"" else mi.skin.get_bind_bone(b)
		if id >= 0:
			result.append([id,mi.skin.get_bind_pose(b),weights[k]])
	return result

# //#GPT: Cache the buckle box and a bounded grid of outer support vertices in rest space.
func prepare() -> void:
	sources.clear()
	anchor.clear()
	bones.clear()
	var ids: PackedInt32Array = belt.get_meta("sf3d_buckle_points",PackedInt32Array())
	if ids.is_empty(): return
	var arc: Dictionary = belt.get_meta("sf3d_buckle")
	var angle := deg_to_rad(float(arc.angle))
	var normal := Vector3(sin(angle),0,cos(angle))
	var basis := Basis(Vector3.UP.cross(normal),Vector3.UP,normal)
	var low := Vector3(INF,INF,INF)
	var high := -low
	var members := {}
	for k in ids: members[k] = true
	var off := 0
	for s in belt.mesh.get_surface_count():
		var a := belt.mesh.surface_get_arrays(s)
		var vertices: PackedVector3Array = a[Mesh.ARRAY_VERTEX]
		for i in vertices.size():
			if not members.has(off+i): continue
			var q := basis.transposed()*vertices[i]
			low = low.min(q)
			high = high.max(q)
			if anchor.is_empty(): anchor = binding(belt,a,i)
		off += vertices.size()
	if anchor.is_empty(): return
	half = (high-low)*0.5
	frame = Transform3D(basis,basis*((low+high)*0.5))
	mm = E._height(rig)/1750.0
	var level := E._cinch_level(belt)
	if mm <= 0 or half.x < mm or half.y < mm: return
	var inv := (belt.transform * frame).affine_inverse()
	for part in rig.get_children():
		if not (part is MeshInstance3D and part.visible and part.skin and part.has_meta("sf3d_piece")): continue
		if part.get_meta("sf3d_kind","") not in ["cuirass","torso","hauberk"] or not E._supports_band(part,level): continue
		var tr: Transform3D = inv * part.transform
		var grid := {}
		for s in part.mesh.get_surface_count():
			var mat: Material = part.mesh.surface_get_material(s)
			if not mat: continue
			var tag := mat.resource_name.to_lower().get_slice(".",0)
			if not tag.ends_with("_plate") and not tag.ends_with("_mail"): continue
			var a: Array = part.mesh.surface_get_arrays(s)
			var vertices: PackedVector3Array = a[Mesh.ARRAY_VERTEX]
			for i in vertices.size():
				var q := tr * vertices[i]
				if absf(q.x)>half.x*2 or absf(q.y)>half.y*2.5 or absf(q.z)>45*mm: continue
				var cell := Vector2i(floori(q.x/half.x*4),floori(q.y/half.y*3))
				if grid.has(cell) and grid[cell][0] >= q.z: continue
				grid[cell] = [q.z,vertices[i],a,i]
		for record in grid.values():
			var skin := binding(part,record[2],record[3])
			if not skin.is_empty():
				# Precompute each point in joint space. Only the joint poses change.
				for bind in skin:
					bones[bind[0]] = Transform3D.IDENTITY
					bind[1] = bind[1]*record[1]
				sources.append([part,skin])
	print("SF3D_BUCKLE samples ",sources.size())

# //#GPT: Use the same normalized transforms as the rigid buckle vertices.
func pose(weights: Array) -> Transform3D:
	var mix := Transform3D(Basis(Vector3.ZERO,Vector3.ZERO,Vector3.ZERO),Vector3.ZERO)
	for bind in weights:
		var t: Transform3D = rig.get_bone_global_pose(bind[0])*bind[1]
		var w: float = bind[2]
		mix.origin += t.origin*w
		mix.basis.x += t.basis.x*w
		mix.basis.y += t.basis.y*w
		mix.basis.z += t.basis.z*w
	return mix

# //#GPT: A front fastening rides up as both thighs compress the hem. A single stride stays free.
func compression() -> float:
	if hips < 0 or legs.size() != 2 or frame.basis.z.z < 0.5: return 0.0
	var local := rig.get_bone_global_rest(hips).basis*rig.get_bone_global_pose(hips).basis.inverse()
	var angle := PI
	for leg in legs:
		var axis := local*(rig.get_bone_global_pose(leg[1]).origin-rig.get_bone_global_pose(leg[0]).origin)
		angle = minf(angle,wrapf(atan2(axis.z,-axis.y)-leg[2],-PI,PI))
	return smoothstep(0.7,1.35,angle)


# //#GPT: The contact fades outside the fastening and never accumulates across seeks.
func drive() -> void:
	if not belt.visible or not belt.mesh: return
	var id := belt.mesh.get_instance_id()
	if cache_id != id:
		cache_id = id
		prepare()
		band.prepare(self)
	band.drive(self)
	var shift := Vector3.ZERO
	var centre := Vector3.ZERO
	var side := Vector3.RIGHT
	if not sources.is_empty():
		var current := pose(anchor)*frame
		if absf(current.basis.determinant()) < 0.0001: return
		var inv := current.affine_inverse()
		var lift := 0.0
		for bone in bones:
			bones[bone] = rig.get_bone_global_pose(bone)
		var active := false
		for source in sources:
			if not is_instance_valid(source[0]) or not source[0].visible: continue
			var p := Vector3.ZERO
			for bind in source[1]:
				p += (bones[bind[0]]*bind[1])*bind[2]
			var q: Vector3 = inv*p
			var edge := maxf(absf(q.x)/half.x,absf(q.y)/half.y)
			if edge >= 1.4: continue
			active = true
			lift = maxf(lift,(q.z + half.z + 6.0*mm)*(1.0-smoothstep(1.0,1.4,edge)))
		var fold := compression()*minf(half.y,24.0*mm) if active else 0.0
		shift = current.basis.z.normalized()*minf(lift+fold,mm*30.0)
		shift += current.basis.y.normalized()*fold*1.05
		centre = belt.transform.affine_inverse()*current.origin
		side = (belt.transform.basis.inverse()*current.basis.x).normalized()
		shift = belt.transform.basis.inverse()*shift
	for mat in materials:
		mat.set_shader_parameter("buckle_centre",Vector4(centre.x,centre.y,centre.z,half.x*1.85))
		mat.set_shader_parameter("buckle_axis",Vector4(side.x,side.y,side.z,half.x*1.1))
		mat.set_shader_parameter("buckle_shift",Vector4(shift.x,shift.y,shift.z,half.length()*1.55 if shift.length_squared()>0.0 else 0.0))
