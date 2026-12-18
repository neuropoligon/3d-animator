extends Node
## Joint envelopes in skinned mesh space. Each anchor can also follow a rigid outer panel.
const E = preload("res://sf3d_equip.gd")
const Contact = preload("res://sf3d_contact.gd")
var contact: RefCounted
var cuffs: RefCounted
const FABRIC = ["hauberk","undercloth","trousers","skirt"]
const ARMS = ["bracer","rerebrace","elbow","hauberk","undercloth","cuirass"]
const LEGS = ["trousers","skirt","tassets","greave","cuisse","poleyn","hauberk","undercloth","cuirass"]
const PATCH = """
uniform float sf_motion[8];
uniform vec4 sf_joint[8];
uniform vec4 sf_cover[8];
void fit_joint(inout vec3 p, inout vec3 n, int i) {
	vec4 j = sf_joint[i];
	if (j.w == 0.0 || sf_motion[i] == 0.0) return;
	bool tuck_only = j.w < 0.0;
	j.w = abs(j.w);
	vec3 d = p-j.xyz;
	float r = length(d);
	if (r > j.w*1.65 || r < j.w*0.35) return;
	vec3 dir = d/r;
	float gap = j.w-r;
	float lift = min(0.18*j.w, 0.5*(gap+sqrt(gap*gap+0.006*j.w*j.w)));
	lift *= smoothstep(0.35,0.7,r/j.w)*(1.0-smoothstep(1.0,1.25,r/j.w));
	vec4 c = sf_cover[i];
	if (tuck_only) lift = 0.0;
	float tuck = 0.0;
	if (c.w > 0.0) {
		float near_panel = 1.0-smoothstep(0.15,0.85,distance(p,c.xyz)/j.w);
		tuck = min(0.085*j.w,max(0.0,r+lift-c.w+0.045*j.w))*near_panel;
	}
	p += dir*(lift-tuck)*sf_motion[i];
	n = normalize(mix(n,dir*sign(dot(n,dir)),lift/j.w*sf_motion[i]));
}
"""
var rig: Skeleton3D
var part: MeshInstance3D
var surfaces: Array[ShaderMaterial] = []
var joints := []
var covers := []
var h: float

# //#GPT: Rotate the lower front around the belt separately for each thigh. Leave the back hanging.
const DRAPE = """
uniform mat4 hem_frame;
uniform vec3 hem_bend;
uniform vec2 hem_lag;
uniform vec3 hem_down;
void drape_mail(inout vec3 p, inout vec3 n) {
	if (hem_bend.z <= 0.0) return;
	vec3 q = (hem_frame * vec4(p,1.0)).xyz / hem_bend.z;
	if (q.y > 0.36 || q.y < -2.0) return;
	float flex = mix(hem_bend.y,hem_bend.x,smoothstep(-0.33,0.33,q.x));
	float panel = smoothstep(-0.52,0.38,q.z);
	float slack = 1.0-smoothstep(-0.37,0.39,q.y);
	float lag = mix(hem_lag.y,hem_lag.x,smoothstep(-0.33,0.33,q.x));
	float angle = (flex+lag*slack)*panel*slack;
	float c = cos(angle), s = sin(angle);
	mat2 bend = mat2(vec2(c,-s),vec2(s,c));
	vec2 offset = q.yz - vec2(0.24,clamp(q.z*0.68,0.0,0.42));
	mat3 local = mat3(hem_frame);
	mat3 back = inverse(local);
	// Ease the sides toward the raised leg and let the loose rear edge hang inward.
	vec2 move = bend*offset-offset;
	float fold = flex*slack*slack;
	move.y += 0.095*fold*(1.0-panel);
	float gather = -0.07*q.x*fold*(1.0-panel);
	// The belt pins the top. Gravity pulls the free edge down, away from contact.
	float load = smoothstep(0.12,1.22,flex);
	float free_edge = slack*slack*(1.0-panel*load);
	vec3 drop = hem_down*(0.059*free_edge);
	float phase = 17.0*q.y + 2.4*abs(q.x) + 1.8*lag;
	float amplitude = 0.034*load*panel*slack*(1.0-smoothstep(0.62,1.22,-q.y));
	vec3 ridge = normalize(vec3(0.55*q.x,0.0,0.62));
	vec3 ripple = ridge*amplitude*(0.65+sin(phase));
	p += back*(vec3(gather,move)+drop+ripple)*hem_bend.z;
	vec3 normal = local*n;
	normal.y -= dot(normal,ridge)*17.0*amplitude*cos(phase);
	normal.yz = bend*normal.yz;
	n = normalize(back*normal);
}
"""
const Support = preload("res://sf3d_mail_support.gd")
var support
var knees := []
var mail_materials: Array[ShaderMaterial] = []

var player: AnimationPlayer
var hem_time := -1.0
var hem_clip := ""
var hanging := Vector2.ZERO
var speed := Vector2.ZERO
var previous := Vector2.ZERO

# //#GPT: Track contact without lag on lift. Let the lower edge settle on release.
func settle(target: Vector2, clip: String, time: float) -> Vector2:
	var dt := time - hem_time
	var reset := hem_time < 0.0 or clip != hem_clip or dt < 0.0 or dt > 0.12
	hem_clip = clip
	hem_time = time
	if reset or (is_zero_approx(dt) and not previous.is_equal_approx(target)):
		hanging = target
		speed = Vector2.ZERO
	elif dt > 0.000001:
		# Interpolate the drive in short substeps, also at low frame rates.
		var steps := ceili(dt*180.0)
		var step := dt / steps
		for k in steps:
			var contact := previous.lerp(target,float(k+1)/steps)
			speed += ((contact-hanging)*390.0-speed*30.0)*step
			hanging += speed*step
			for i in 2:
				var bound := minf(1.42,contact[i]+0.24)
				if hanging[i] < contact[i]:
					hanging[i] = contact[i]
					speed[i] = maxf(0.0,speed[i])
				elif hanging[i] > bound:
					hanging[i] = bound
					speed[i] = minf(0.0,speed[i])
	previous = target
	return hanging-target

# //#GPT: Never reuse the previous outfit's motion after an equipment change.
func reset_hem() -> void:
	hem_time = -1.0
	if part.visible: update_hem()

# //#GPT: Signed flexion in the pelvis frame ignores root rotation and neutral leg splay.
func update_hem() -> void:
	if not is_inside_tree() or not rig.is_inside_tree(): return
	var origin := rig.get_bone_global_rest(hips)
	var frame := origin * rig.get_bone_global_pose(hips).affine_inverse()
	var bend := Vector3(0,0,span)
	for i in 2:
		var rest := rig.get_bone_global_rest(knees[i]).origin-rig.get_bone_global_rest(thighs[i]).origin
		var axis := frame.basis*(rig.get_bone_global_pose(knees[i]).origin-rig.get_bone_global_pose(thighs[i]).origin)
		var angle := wrapf(atan2(axis.z,-axis.y)-atan2(rest.z,-rest.y),-PI,PI)
		bend[i] = clampf((angle-0.05)*0.84,0.0,1.38)
	var lag := Vector2.ZERO
	if is_instance_valid(player) and player.assigned_animation != "":
		lag = settle(Vector2(bend.x,bend.y), player.assigned_animation, player.current_animation_position)
	else:
		hem_time = -1.0
	var down := (frame.basis * rig.global_transform.basis.inverse() * Vector3.DOWN).normalized()
	var tr := frame * rig.global_transform.affine_inverse() * part.global_transform
	tr.origin -= origin.origin
	for mat in mail_materials:
		mat.set_shader_parameter("hem_frame",tr)
		mat.set_shader_parameter("hem_bend",bend)
		mat.set_shader_parameter("hem_lag",lag)
		mat.set_shader_parameter("hem_down",down)
	if support: support.update(self)

# //#GPT: Skip rigs without both hip and knee pairs.
func setup_hem() -> bool:
	hips = E._bone_named(rig,"hips")
	thighs = [E._bone_named(rig,"leftupleg"), E._bone_named(rig,"rightupleg")]
	knees = [E._bone_named(rig,"leftleg"), E._bone_named(rig,"rightleg")]
	if hips < 0 or thighs.has(-1) or knees.has(-1): return false
	span = rig.get_bone_global_rest(thighs[0]).origin.distance_to(rig.get_bone_global_rest(thighs[1]).origin)
	return span > 0.001

# //#GPT: Tuck the upper front of the trousers under mail in the moving pelvic frame.
const HIP_PATCH = """
uniform mat4 sf_pelvis;
uniform vec3 sf_flex;
void tuck_waist(inout vec3 p) {
	if (sf_flex.z <= 0.0) return;
	vec3 q = (sf_pelvis * vec4(p,1.0)).xyz / sf_flex.z;
	float side = smoothstep(-0.2,0.2,q.x);
	float load = mix(sf_flex.y,sf_flex.x,side);
	float band = 1.0-smoothstep(0.16,0.40,abs(q.y));
	float flank = smoothstep(0.05,0.28,abs(q.x))*(1.0-smoothstep(0.56,0.76,abs(q.x)));
	float front = smoothstep(-0.10,0.24,q.z);
	// Start the tuck below the hip crease and blend it out at the fly.
	float taper = smoothstep(-0.24,-0.05,q.y);
	p -= inverse(mat3(sf_pelvis))[0]*(0.205*q.x*sf_flex.z*front*flank*band*load*taper);
}
"""
var hips := -1
var thighs := []
var span := 0.0
var layers := []

# //#GPT: Only respond to relative rotation, never to root motion or a hidden inner layer.
func update_mail() -> void:
	if not is_inside_tree() or not rig.is_inside_tree(): return
	var enabled := layers.any(func(mi): return is_instance_valid(mi) and mi.visible)
	var tr := rig.get_bone_global_rest(hips)*rig.get_bone_global_pose(hips).affine_inverse()*rig.global_transform.affine_inverse()*part.global_transform
	tr.origin -= rig.get_bone_global_rest(hips).origin
	var flex := Vector3.ZERO
	if enabled:
		flex.z = span
		for i in 2:
			var id: int = thighs[i]
			var delta := rig.get_bone_rest(id).basis.get_rotation_quaternion().angle_to(rig.get_bone_pose_rotation(id))
			flex[i] = smoothstep(0.03,0.55,delta)
	for sm in surfaces:
		sm.set_shader_parameter("sf_pelvis",tr)
		sm.set_shader_parameter("sf_flex",flex)

# //#GPT: Only use the companion selected for automatic waist fitting. Manual bakes have no profiles.
func setup_mail(parts: Array) -> bool:
	hips = E._bone_named(rig,"hips")
	thighs = [E._bone_named(rig,"leftupleg"), E._bone_named(rig,"rightupleg")]
	if hips < 0 or thighs.has(-1): return false
	span = rig.get_bone_global_rest(thighs[0]).origin.distance_to(rig.get_bone_global_rest(thighs[1]).origin)
	if span < 0.001: return false
	var path := str(part.get_meta("sf3d_src","")).get_basename()+".clearance.json"
	if not FileAccess.file_exists(path): return false
	var data = JSON.parse_string(FileAccess.get_file_as_string(path))
	if not data is Dictionary or not data.get("profiles") is Dictionary: return false
	for mi in parts:
		if mi.get_meta("sf3d_kind") != "brayette" or mi.get_meta("sf3d_layer") <= part.get_meta("sf3d_layer"): continue
		var name := str(mi.get_meta("sf3d_src","")).get_file().get_basename().trim_prefix("wear_")
		if data.profiles.has(name): layers.append(mi)
	if layers.is_empty(): return false
	for mi in layers: mi.visibility_changed.connect(update_mail)
	rig.skeleton_updated.connect(update_mail)
	return true

# //#GPT: leave unlabelled metal rigid, allow a soft slot even on a single-material AI mesh.
# //#GPT: the generator also calls the main fabric panel "plate" on clothing.
static func soft(kind: String, label: String) -> bool:
	if kind in ["trousers","undercloth"] and label.to_lower().begins_with(kind + "_") and label.to_lower().ends_with("_plate"):
		return true
	var tag := label.to_lower().get_slice("_",label.count("_"))
	return tag in ["mail","cloth","fabric","leather","strap"] or (kind in FABRIC and tag not in ["plate","metal","steel","buckle"])

# //#GPT: Install buckle contact separately from limb compression and cloth drape.
static func install(worn: Dictionary, sk: Skeleton3D, animation: AnimationPlayer = null) -> void:
	if not sk: return
	var parts := []
	for group in worn.values():
		for mi in group:
			if mi.mesh and mi.skin and mi.has_meta("sf3d_layer"):
				parts.append(mi)
	for mi in parts:
		var kind := str(mi.get_meta("sf3d_kind"))
		if kind == "belt":
			preload("res://sf3d_buckle.gd").install(mi,sk,animation)
		if kind not in ARMS and kind not in LEGS: continue
		var node := new()
		node.part = mi
		# //#GPT: Fit chain sleeves only against worn forearm guards.
		if kind=="hauberk": node.cuffs=preload("sf3d_sleeve.gd").new()
		node.rig = sk
		node.h = E._height(sk)
		if kind in ["undercloth","trousers"]:
			node.contact = Contact.new()
			node.contact.bind(node,parts,kind)
		var tuck := kind == "trousers" and node.setup_mail(parts)
		var drape := kind in ["cuirass","hauberk"] and node.setup_hem()
		for s in mi.mesh.get_surface_count():
			var m = mi.mesh.surface_get_material(s)
			var sm := mi.get_surface_override_material(s) as ShaderMaterial
			if not m or not sm or not sm.shader: continue
			# //#GPT: Prefix-tagged kit fabric has its own baked rest fit. Only add the motion pass.
			var dynamic_only := not soft(kind,m.resource_name)
			if dynamic_only and (kind!="trousers" or not m.resource_name.to_lower().ends_with("_trousers_plate") or not node.contact or node.contact.spans.is_empty()): continue
			var key := "void vertex() {"
			if not sm.shader.code.contains(key): continue
			var sh := Shader.new()
			var code := "for(int k=0;k<8;k++){ fit_joint(VERTEX,NORMAL,k); }"
			if tuck: code += " tuck_waist(VERTEX);"
			var patch := HIP_PATCH+PATCH if tuck else PATCH
			if node.contact and not node.contact.spans.is_empty():
				patch += Contact.PATCH
				code = " seat_cloth(VERTEX,0.0);" if dynamic_only else code+" seat_cloth(VERTEX,1.0);"
			if drape and m.resource_name.to_lower().ends_with("_mail"):
				patch += DRAPE + Support.PATCH
				code += " drape_mail(VERTEX,NORMAL); support_mail(VERTEX);"
				if node.cuffs:
					patch+=node.cuffs.FOLD
					code+=" fold_cuff(VERTEX,VERTEX_ID);"
				node.mail_materials.append(sm)
			sh.code = sm.shader.code.replace(key,patch + key + "\n " + code + "\n")
			sm.shader = sh
			node.surfaces.append(sm)
		if node.surfaces.is_empty():
			node.free()
			continue
		mi.add_child(node)
		if node.cuffs: node.cuffs.bind_guards(node,parts)
		node.setup(parts,kind)
		if tuck: node.update_mail()
		if not node.mail_materials.is_empty():
			node.support = Support.new()
			node.support.bind(node,parts)
			node.player = animation
			mi.visibility_changed.connect(node.reset_hem)
			sk.skeleton_updated.connect(node.update_hem)
			node.update_hem()

# //#GPT: two elbows, knees, proximal thighs and shoulders, with separate left and right coverage.
func setup(parts: Array, kind: String) -> void:
	for side in ["left","right"]:
		for spec in [["forearm",0.037,ARMS],["leg",0.052,LEGS],["upleg",0.071,LEGS],["arm",0.056,ARMS]]:
			var id := E._bone_named(rig,side+spec[0])
			if id < 0 or kind not in spec[2]: continue
			var end := E._bone_named(rig,side+"leg") if spec[0]=="upleg" else -1
			var shift := Vector3.ZERO
			if end >= 0:
				shift = rig.get_bone_global_rest(id).affine_inverse()*rig.get_bone_global_rest(end).origin*0.25
			joints.append([id,h*spec[1],shift,spec[0]=="arm" and kind=="cuirass"])
			covers.append([])
	if joints.is_empty(): return
	for other in parts:
		if other.get_meta("sf3d_layer") <= part.get_meta("sf3d_layer"): continue
		sample_panel(other)
		if not other.visibility_changed.is_connected(update_pose): other.visibility_changed.connect(update_pose)
	rig.skeleton_updated.connect(update_pose)
	update_pose()
	print("SF3D_JOINTS ",kind," ",surfaces.size()," ",joints.size()," covered ",covers.filter(func(a): return not a.is_empty()).size())

# //#GPT: keep the outer sample in joint space so it rotates with the limb.
func sample_panel(other: MeshInstance3D) -> void:
	var tr := E._relative(rig,other)
	var points := PackedVector3Array()
	for s in other.mesh.get_surface_count():
		points.append_array(tr * (other.mesh.surface_get_arrays(s)[Mesh.ARRAY_VERTEX] as PackedVector3Array))
	for i in joints.size():
		var j: Array = joints[i]
		var rest := rig.get_bone_global_rest(j[0])
		var centre: Vector3 = rest*j[2]
		var best: float = j[1]*1.55
		var point := Vector3.ZERO
		for p in points:
			var dist := p.distance_to(centre)
			if dist < best and dist > j[1]*0.75:
				best = dist
				point = p
		if best < j[1]*1.55:
			covers[i].append([other,rest.affine_inverse()*point,best])

# //#GPT: preserve the SF3D rest mesh even when another panel is present.
func update_pose() -> void:
	if not is_inside_tree() or not rig.is_inside_tree(): return
	var tr := part.global_transform.affine_inverse()*rig.global_transform
	var scale := tr.basis.get_scale().abs().x
	var a := PackedVector4Array()
	var b := PackedVector4Array()
	if contact and not contact.spans.is_empty(): contact.drive(self,tr,scale)
	if cuffs: cuffs.drive_guards(self,tr)
	var motion := PackedFloat32Array()
	motion.resize(8)
	a.resize(8)
	b.resize(8)
	for i in joints.size():
		var j: Array = joints[i]
		motion[i] = E.joint_motion(rig, j[0])
		var pose := tr*rig.get_bone_global_pose(j[0])
		var p: Vector3 = pose*j[2]
		var limit := INF
		for c in covers[i]:
			if is_instance_valid(c[0]) and c[0].visible and c[2]<limit:
				limit = c[2]
				var q: Vector3 = pose*c[1]
				b[i] = Vector4(q.x,q.y,q.z,limit*scale)
		if not j[3] or limit < INF:
			a[i] = Vector4(p.x,p.y,p.z,j[1]*scale*(-1.0 if j[3] else 1.0))
	for sm in surfaces:
		sm.set_shader_parameter("sf_motion",motion)
		sm.set_shader_parameter("sf_joint",a)
		sm.set_shader_parameter("sf_cover",b)
