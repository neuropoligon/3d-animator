extends Node
const E = preload("sf3d_equip.gd")
const PATCH = """
uniform vec4 sf_knee_center;
uniform vec3 sf_knee_axis;
uniform vec4 sf_knee_fold;
uniform float sf_knee_seam = 0.0;
uniform float sf_knee_gain = 0.0;
void vertex() {
	if (sf_knee_gain > 0.0) {
		vec3 rel = (VERTEX-sf_knee_center.xyz)/sf_knee_center.w;
		float h = dot(rel, sf_knee_axis)-sf_knee_seam;
		float lift = .5*(sqrt(h*h+.009)-h)*(1.-smoothstep(.055,.235,h));
		float fade = 1.-smoothstep(1.08,1.20,length(rel));
		VERTEX += sf_knee_axis*(lift*fade*sf_knee_center.w*sf_knee_gain);
		// Compress only the projecting front of an integrated guard, parallel to the seam.
		float face = dot(rel, sf_knee_fold.xyz);
		VERTEX -= sf_knee_fold.xyz * (sf_knee_fold.w * sf_knee_center.w * smoothstep(-.64,.04,face));
	}
"""
var rig: Skeleton3D
var bones: Array
var pair: Array
var materials := []
var guards := []
var lowers := []
var seam := 0.0
const RIM_CELL := .075
var onset := INF
var rest_bend := 0.0

# //#GPT: handle each independent pair; do not touch authored thigh hinges.
static func attach(room: Node, sk: Skeleton3D, worn: Dictionary) -> void:
	if not sk:return
	FoldedLeg.install(sk,worn)
	for prefix in ["left","right"]:
		var ids := []
		for suffix in ["upleg","leg","foot"]:
			ids.append(E._bone_named(sk,prefix+suffix))
		if ids.has(-1) or sk.get_bone_parent(ids[1])!=ids[0] or sk.get_bone_parent(ids[2])!=ids[1]:continue
		var driver:=new()
		driver.bones=ids
		driver.rig=sk
		var thighs := []
		var shins := []
		var caps := []
		for group in worn.values():
			for mi in group:
				var kind: String=mi.get_meta("sf3d_kind","")
				if kind not in ["cuisse","greave","footwear","poleyn"] or not mi.mesh or not mi.skin:continue
				if not mi.transform.is_equal_approx(Transform3D.IDENTITY) or mi.has_meta("sf3d_panel_pose"):continue
				var box: AABB=mi.mesh.get_aabb()
				if not (box.position.x>0 if prefix=="left" else box.end.x<0):continue
				if kind=="poleyn":caps.append(mi)
				elif kind=="cuisse":thighs.append(mi)
				else:shins.append(mi)
		if thighs.size()!=1 or not driver.bind(thighs[0],shins):
			driver.free()
			continue
		for cap in caps:driver.bind_guard(cap)
		room.add_child(driver)
		sk.skeleton_updated.connect(driver.update)
		thighs[0].visibility_changed.connect(driver.update)
		for option in driver.lowers:option[0].visibility_changed.connect(driver.update)
		driver.update()
		print("KNEE_PAIR ",prefix," contact_deg=",rad_to_deg(driver.onset)," variants=",driver.lowers.size())

const GUARD = """
uniform vec4 sf_guard_center;
uniform vec3 sf_guard_front;
uniform float sf_guard_gain = 0.;
void vertex() {
	if (sf_guard_gain>0.) {
		float depth=dot(VERTEX-sf_guard_center.xyz,sf_guard_front)/sf_guard_center.w;
		VERTEX-=sf_guard_front*(sf_guard_center.w*sf_guard_gain*smoothstep(-.04,.205,depth));
	}
"""

# //#GPT: Compress only the crown ahead of the knee. Keep the strap and rear anchors seated.
func bind_guard(mi:MeshInstance3D) -> void:
	if mi.mesh.get_blend_shape_count() or not mi.get_meta("sf3d_weld",{}).is_empty():return
	var center:=rig.get_bone_global_rest(bones[1]).origin
	var span:=rig.get_bone_global_rest(bones[0]).origin.distance_to(center)
	if mi.mesh.get_aabb().get_center().distance_to(center)>span*.5:return
	for i in mi.mesh.get_surface_count():
		var mat:=mi.get_surface_override_material(i) as ShaderMaterial
		if not mat or not mat.shader or not mat.shader.code.contains("void vertex() {"):continue
		if mat.shader.code.contains("sf_guard_gain") or mat.shader.code.contains("sf_motion["):continue
		var shader:=Shader.new()
		shader.code=mat.shader.code.replace("void vertex() {",GUARD)
		mat.shader=shader
		guards.append(mat)

# //#GPT: Validate each rim first. A short shoe or a hidden spare cannot disable a fitted greave.
func bind(thigh: MeshInstance3D, shins: Array) -> bool:
	var rims := {}
	materials=eligible(thigh,0,rims)
	if materials.is_empty():return false
	var center:=rig.get_bone_global_rest(bones[1]).origin
	var up:=rig.get_bone_global_rest(bones[0]).origin-center
	rest_bend=up.angle_to(center-rig.get_bone_global_rest(bones[2]).origin)
	for shin in shins:
		var entries:=eligible(shin,1,rims)
		if entries.is_empty():continue
		pair=[thigh,shin]
		var contact:=maxf(rest_bend,contact_angle())
		if not is_finite(contact):continue
		lowers.append([shin,contact,rims[shin]])
		materials.append_array(entries)
	if lowers.is_empty():return false
	for entry in materials:
		var shader:=Shader.new()
		shader.code=entry[0].shader.code.replace("void vertex() {",PATCH)
		entry[0].shader=shader
	return true

# //#GPT: Prefer the outer greave when a boot and a plate are worn together.
func select_lower() -> void:
	var chosen: Array=[]
	for option in lowers:
		if not is_instance_valid(option[0]) or not option[0].is_visible_in_tree():continue
		chosen=option
		if option[0].get_meta("sf3d_kind","")=="greave":break
	if chosen.is_empty():
		pair[1]=null
		onset=INF
		seam=0.
		return
	pair[1]=chosen[0]
	onset=chosen[1]
	seam=chosen[2]

# //#GPT: Test local shin weights near the knee. An articulated foot may use ankle and toe bones.
func eligible(mi: MeshInstance3D, side: int, rims: Dictionary) -> Array:
	if mi.mesh.get_blend_shape_count()>0 or not mi.get_meta("sf3d_weld",{}).is_empty():return []
	var slots := E._bind_slots(mi,rig)
	var slot: int = slots.get(E._bone_key(rig.get_bone_name(bones[side])),-1)
	if slot<0:return []
	var knee := rig.get_bone_global_rest(bones[1]).origin
	var end := rig.get_bone_global_rest(bones[side*2]).origin
	var span := knee.distance_to(end)
	if span<.001:return []
	var axis := (end-knee)/span
	# //#GPT: An ankle-only shoe adjustment leaves the original knee rim usable.
	var original:Mesh=mi.get_meta("sf3d_clearance_base",mi.mesh)
	if mi.has_meta("sf3d_clearance_out") and (side==0 or original.get_surface_count()!=mi.mesh.get_surface_count()):return []
	var nearest := INF
	var entries := []
	for s in mi.mesh.get_surface_count():
		var mat:=mi.get_surface_override_material(s) as ShaderMaterial
		if not mat or not mat.shader or not mat.shader.code.contains("void vertex() {"):return []
		for marker in ["sf_cap_turn","sf_knee_center","sf_motion[","sf_mail_"]:
			if mat.shader.code.contains(marker):return []
		entries.append([mat,side,mi])
		var a := mi.mesh.surface_get_arrays(s)
		if a[Mesh.ARRAY_WEIGHTS]==null or a[Mesh.ARRAY_BONES]==null:return []
		var v: PackedVector3Array = a[Mesh.ARRAY_VERTEX]
		var before:PackedVector3Array=original.surface_get_arrays(s)[Mesh.ARRAY_VERTEX] if original!=mi.mesh else v
		if before.size()!=v.size():return []
		var j: PackedInt32Array = a[Mesh.ARRAY_BONES]
		var w: PackedFloat32Array = a[Mesh.ARRAY_WEIGHTS]
		var stride := int(j.size()/v.size())
		for i in v.size():
			var h := (v[i]-knee).dot(axis)/span
			if original!=mi.mesh and h<.45 and not v[i].is_equal_approx(before[i]):return []
			nearest=minf(nearest,h)
			if side==1 and h>.72:continue
			var weight := 0.
			for k in range(i*stride,(i+1)*stride):
				if j[k]==slot:weight+=w[k]
			if weight<(.85 if side==0 else .75):return []
	if nearest<=(-.15 if side==0 else -.30) or nearest>=.45:return []
	rims[mi]=clampf(-.5*nearest,0.,.12)
	return entries

# //#GPT: compare the facing rims in knee-centred cylindrical coordinates.
# Only points with similar radius and lateral position can meet during flexion.
func contact_angle() -> float:
	var knee:=rig.get_bone_global_rest(bones[1]).origin
	var ends:=[rig.get_bone_global_rest(bones[0]).origin,rig.get_bone_global_rest(bones[2]).origin]
	var span:=minf(knee.distance_to(ends[0]),knee.distance_to(ends[1]))
	if span<.001:return INF
	var bins:={}
	var first:=INF
	for side in 2:
		var axis:Vector3=(ends[side]-knee).normalized()
		var rear:=Vector3.FORWARD.slide(axis).normalized()
		if rear.is_zero_approx():return INF
		var lateral:=axis.cross(rear)*(1. if side==0 else -1.)
		var mesh:Mesh=pair[side].mesh
		for surface in mesh.get_surface_count():
			var a:=mesh.surface_get_arrays(surface)
			var points:PackedVector3Array=a[Mesh.ARRAY_VERTEX]
			var indices:PackedInt32Array=a[Mesh.ARRAY_INDEX] if a[Mesh.ARRAY_INDEX]!=null else PackedInt32Array()
			var used:=PackedByteArray()
			used.resize(points.size())
			if indices.is_empty():used.fill(1)
			for i in indices:used[i]=1
			for i in points.size():
				if not used[i]:continue
				var q:=(points[i]-knee)/span
				var depth:=q.dot(rear)
				var height:=q.dot(axis)
				var radius:=Vector2(height,depth).length()
				if depth<=0. or radius>=1. or height>=.8:continue
				var point:=Vector2(q.dot(lateral),radius)
				var cell:=Vector2i((point/RIM_CELL).floor())
				var angle:=atan2(height,depth)
				if side==0:
					if not bins.has(cell):bins[cell]=[]
					bins[cell].append(Vector3(point.x,point.y,angle))
					continue
				for x in range(-1,2):
					for y in range(-1,2):
						var key:=cell+Vector2i(x,y)
						if not bins.has(key):continue
						for sample:Vector3 in bins[key]:
							if angle+sample.z>=first:continue
							if point.distance_squared_to(Vector2(sample.x,sample.y))<=RIM_CELL*RIM_CELL:
								first=angle+sample.z
	return first

# //#GPT: keep the hand-fitted rest pose unchanged even on pre-bent skeletons.
static func response(angle:float, rest:float, contact:float) -> float:
	if not is_finite(contact) or angle<=rest:return 0.
	var start:=maxf(rest,contact-deg_to_rad(2.))
	# A raised knee guard can already overlap at rest. Ease in over a wider arc.
	var ramp := 14. if contact<=rest else 3.
	return smoothstep(start,maxf(start+deg_to_rad(ramp),contact+deg_to_rad(3.5)),angle)

# //#GPT: Seat integrated and independent knee guards with separate flexion curves.
func update() -> void:
	select_lower()
	var a:=rig.get_bone_global_pose(bones[0]).origin
	var c:=rig.get_bone_global_pose(bones[1]).origin
	var b:=rig.get_bone_global_pose(bones[2]).origin
	var span:=minf(a.distance_to(c),b.distance_to(c))
	var u:=(a-c).normalized()
	var v:=(b-c).normalized()
	var axis:=(u-v).normalized()
	var gain:=response(u.angle_to(-v),rest_bend,onset)
	if span<.001 or axis.is_zero_approx():gain=0.
	if not is_instance_valid(pair[0]) or not pair[0].is_visible_in_tree() or pair[1]==null:gain=0.
	var front:=-(u+v).normalized()
	for mat in guards:
		mat.set_shader_parameter("sf_guard_center",Vector4(c.x,c.y,c.z,span))
		mat.set_shader_parameter("sf_guard_front",front)
		mat.set_shader_parameter("sf_guard_gain",gain*.105*smoothstep(deg_to_rad(88.),deg_to_rad(138.),u.angle_to(-v)))
	var fold:=smoothstep(deg_to_rad(52.),deg_to_rad(140.),u.angle_to(-v))*gain*minf(.24,3.2*seam)
	for entry in materials:
		var mat:ShaderMaterial=entry[0]
		if entry[1]==1 and entry[2]!=pair[1]:
			mat.set_shader_parameter("sf_knee_gain",0.)
			continue
		mat.set_shader_parameter("sf_knee_gain",gain)
		if gain<=0.:continue
		mat.set_shader_parameter("sf_knee_fold",Vector4(front.x,front.y,front.z,fold if entry[1]==1 else 0.))
		mat.set_shader_parameter("sf_knee_seam",seam if entry[1]==0 else -seam)
		mat.set_shader_parameter("sf_knee_center",Vector4(c.x,c.y,c.z,span))
		mat.set_shader_parameter("sf_knee_axis",axis if entry[1]==0 else -axis)


# //#GPT: Turn the folded leg as one chain only when the boot crosses under a raised thigh.
class FoldedLeg extends SkeletonModifier3D:
	var legs := []
	var shoes := []
	var last_turn := Vector2.ZERO

	static func install(sk: Skeleton3D,worn:Dictionary) -> void:
		if sk.has_node("SF3DFoldedLeg"):return
		var node:=FoldedLeg.new()
		for prefix in ["left","right"]:
			var ids:=[]
			for suffix in ["upleg","leg","foot"]:
				var id:=E._bone_named(sk,prefix+suffix)
				if id<0 or (not ids.is_empty() and sk.get_bone_parent(id)!=ids.back()):
					node.free()
					return
				ids.append(id)
			node.legs.append(ids)
		var parent:=sk.get_bone_parent(node.legs[0][0])
		if parent<0 or parent!=sk.get_bone_parent(node.legs[1][0]):
			node.free()
			return
		for group in worn.values():
			for mi in group:
				if mi.mesh and mi.skin and mi.get_meta("sf3d_kind","")=="footwear":
					var box:AABB=mi.transform*mi.mesh.get_aabb()
					node.shoes.append([mi,box.end.x>0.,box.position.x<0.])
		if node.shoes.is_empty():
			node.free()
			return
		node.name="SF3DFoldedLeg"
		sk.add_child(node)

	# //#GPT: Pose-space gates keep both planted feet unchanged during locomotion.
	func _process_modification() -> void:
		var sk:=get_skeleton()
		last_turn=Vector2.ZERO
		if not sk:return
		for side in 2:
			var worn:=false
			for shoe in shoes:
				if shoe[side+1] and is_instance_valid(shoe[0]) and shoe[0].is_visible_in_tree():
					worn=true
					break
			if not worn:continue
			var ids:Array=legs[side]
			var other:Array=legs[1-side]
			var hip:=sk.get_bone_global_pose(ids[0]).origin
			var knee:=sk.get_bone_global_pose(ids[1]).origin
			var ankle:=sk.get_bone_global_pose(ids[2]).origin
			var far:=sk.get_bone_global_pose(other[0]).origin
			var raised:=sk.get_bone_global_pose(other[1]).origin
			var span:=knee.distance_to(ankle)
			if span<.001:continue
			var outward:=(hip-far).slide(Vector3.UP).normalized()
			var level:=maxf(absf(knee.y-hip.y),absf(ankle.y-knee.y))/span
			var weight:=1.-smoothstep(.15,.43,level)
			weight*=smoothstep(.38,.78,(raised-far).normalized().y)
			weight*=smoothstep(.32,.68,(knee-hip).normalized().dot(outward))
			weight*=smoothstep(.4,.86,(knee-ankle).dot(outward)/span)
			weight*=1.-smoothstep(.56,.82,ankle.distance_to(far.lerp(raised,.5))/span)
			if weight<.0001:continue
			var parent:=sk.get_bone_global_pose(sk.get_bone_parent(ids[0])).basis
			var axis:=(parent.inverse()*Vector3.UP).normalized()
			last_turn[side]=deg_to_rad(14.)*weight*(1. if side==0 else -1.)
			var q:=Quaternion(axis,last_turn[side])*sk.get_bone_pose_rotation(ids[0])
			sk.set_bone_pose_rotation(ids[0],q.normalized())
