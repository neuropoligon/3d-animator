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


# //#GPT: Use the pelvis frame after skinning and any fitted rim or buckle correction.
class HipClearance extends Node:
	const Support=preload("res://sf3d_thigh_support.gd")
	var support:=Support.new()
	const PATCH_WAIST = Support.PATCH + """
uniform mat4 sf_pelvis;
uniform mat4 sf_pelvis_local;
uniform vec3 sf_load;
uniform float sf_deep;
uniform bool sf_is_belt;
uniform sampler2D sf_waist_zone : filter_nearest, repeat_disable;
void seat_waist(inout vec3 p, int id) {
	float amount = max(sf_load.z,max(sf_load.x,sf_load.y));
	if (amount <= 0.0001 && (sf_is_belt || max(sf_thigh_mix.x,sf_thigh_mix.y)<=0.0001)) return;
	vec2 zones = texelFetch(sf_waist_zone,ivec2(id%256,id/256),0).rg;
	float zone = zones.r;
	float contact = max(zone, zones.g*sf_deep);
	if (contact<=0.) return;
	vec3 q = (sf_pelvis_local*vec4(p,1.)).xyz;
	float side = smoothstep(-.32,.32,q.x);
	float load = max(sf_load.z,mix(sf_load.y,sf_load.x,side));
	float h = q.y - (.10+.75*smoothstep(-.94,.13,q.z));
	float thigh = .65+.35*smoothstep(.03,.56,abs(q.x));
	q.y += .5*(sqrt(h*h+.04)-h)*load*thigh*zone;
	if (sf_is_belt) q.xz *= 1.+.095*amount;
	else if(q.y<1.1) q.y+=thigh_lift(q)*min(1.,3.*contact);
	p = (sf_pelvis*vec4(q,1.)).xyz;
}
"""
	const MARK := "vec4 v = MODELVIEW_MATRIX * vec4(VERTEX, 1.0);"
	var sk: Skeleton3D
	var bones := []
	var rest := []
	var span := 0.
	var targets := []
	var plates := []
	var last_deep := 0.
	var last_load := Vector3(-1.,0.,0.)
	var last_frame := Transform3D.IDENTITY

	# //#GPT: Resolve the fitted parts once. No character or clip names are needed.
	static func attach(room: Node, rig: Skeleton3D, worn: Dictionary) -> void:
		if not rig:return
		var driver:=HipClearance.new()
		driver.sk=rig
		if not driver.configure(worn):
			driver.free()
			return
		room.add_child(driver)
		rig.skeleton_updated.connect(driver.update)
		for group in driver.plates:group[0].visibility_changed.connect(driver.update)
		driver.update()
		print("SF3D_HIP_CLEARANCE ",driver.targets.size())

	func configure(worn: Dictionary) -> bool:
		for key in ["hips","spine","spine1","leftupleg","leftleg","rightupleg","rightleg"]:
			var id:=E._bone_named(sk,key)
			if id<0:return false
			bones.append(id)
			rest.append(sk.get_bone_global_rest(id))
		for i in [1,2,4,6]:
			if sk.get_bone_parent(bones[i])!=bones[i-1]:return false
		span=rest[1].origin.y-rest[0].origin.y
		if span<.001:return false
		for group in worn.values():
			for mi in group:
				if not mi.mesh or not mi.skin or not mi.transform.is_equal_approx(Transform3D.IDENTITY):continue
				if mi.get_meta("sf3d_kind","")=="cuisse":
					var box: AABB=mi.mesh.get_aabb()
					if box.position.x>0 or box.end.x<0:plates.append([mi,0 if box.position.x>0 else 1])
		if plates.is_empty():return false
		for entry in plates:support.register(entry[0],rest[0].origin,span)
		for group in worn.values():
			for mi in group:
				var kind: String=mi.get_meta("sf3d_kind","")
				if kind not in ["cuirass","belt"] or not mi.mesh or not mi.skin:continue
				if not mi.transform.is_equal_approx(Transform3D.IDENTITY) or mi.has_meta("sf3d_clearance_out"):continue
				var low:float=(mi.mesh.get_aabb().position.y-rest[0].origin.y)/span
				if low<-.65 or low>1.45:continue
				for s in mi.mesh.get_surface_count():bind_surface(mi,s,kind=="belt")
		return not targets.is_empty()

	# //#GPT: Keep the belt zone fixed. A deep bow brings a higher row of chest plates to the thigh.
	func bind_surface(mi:MeshInstance3D,s:int,belt:bool) -> void:
		var mat:=mi.get_surface_override_material(s) as ShaderMaterial
		if not mat or not mat.shader:return
		var code:=mat.shader.code
		if not code.contains(MARK) or code.contains("sf_waist_zone") or not code.contains("void vertex() {"):return
		var points:PackedVector3Array=mi.mesh.surface_get_arrays(s)[Mesh.ARRAY_VERTEX]
		var zone:=Image.create(256,ceili(points.size()/256.),false,Image.FORMAT_RGF)
		var used:=false
		for i in points.size():
			var h:float=(points[i].y-rest[0].origin.y)/span
			if h>=2.96 or (belt and h>=2.1):continue
			zone.set_pixel(i%256,i>>8,Color(1.-smoothstep(1.34,2.1,h),0. if belt else 1.-smoothstep(1.96,2.96,h),0))
			used=true
		if not used:return
		var shader:=Shader.new()
		shader.code=code.replace("void vertex() {",PATCH_WAIST+"void vertex() {").replace(MARK,"seat_waist(VERTEX,VERTEX_ID);\n"+MARK)
		mat.shader=shader
		mat.set_shader_parameter("sf_waist_zone",ImageTexture.create_from_image(zone))
		mat.set_shader_parameter("sf_is_belt",belt)
		targets.append(mat)

	# //#GPT: Update measured plate clearance even when the bend threshold has not been reached.
	func update() -> void:
		var hips:Transform3D=sk.get_bone_global_pose(bones[0])*rest[0].affine_inverse()
		var inv:=hips.basis.inverse()
		var pressure:=Vector3.ZERO
		var deep:=0.
		var present:=false
		for plate in plates:
			if not is_instance_valid(plate[0]) or not plate[0].is_visible_in_tree():continue
			present=true
			var side:int=plate[1]
			var i:=3+side*2
			var v:=inv*(sk.get_bone_global_pose(bones[i+1]).origin-sk.get_bone_global_pose(bones[i]).origin)
			var relaxed:Vector3=rest[i+1].origin-rest[i].origin
			var start:=maxf(54.,rad_to_deg(atan2(relaxed.z,-relaxed.y)))
			pressure[side]=smoothstep(start,maxf(start+8.,88.),rad_to_deg(atan2(v.z,-v.y)))
		if present:
			for j in [1,2]:
				var axis:Vector3=inv*(sk.get_bone_global_pose(bones[j]).basis*rest[j].basis.inverse()).y
				var bend:=rad_to_deg(atan2(axis.z,axis.y))
				if j==1:deep=smoothstep(62.,78.,bend)
				pressure.z=maxf(pressure.z,smoothstep(28.,70.,bend) if j==1 else smoothstep(24.,48.,bend))
		var frame:=hips*Transform3D(Basis.IDENTITY.scaled(Vector3.ONE*span),rest[0].origin)
		var changed:=support.refresh(sk,bones,rest,frame,plates,pressure)
		if not changed and last_deep==deep and last_load==pressure and last_frame==frame:return
		last_deep=deep
		last_load=pressure
		last_frame=frame
		var local:=frame.affine_inverse()
		for mat in targets:
			if changed:
				mat.set_shader_parameter("sf_thigh_mix",support.blend)
				mat.set_shader_parameter("sf_thigh_planes",support.planes)
			mat.set_shader_parameter("sf_deep",deep)
			mat.set_shader_parameter("sf_load",pressure)
			mat.set_shader_parameter("sf_pelvis_local",local)
			mat.set_shader_parameter("sf_pelvis",frame)
