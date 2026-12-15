extends Node
## Joint envelopes in skinned mesh space. Each anchor can also follow a rigid outer panel.
const E = preload("res://sf3d_equip.gd")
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

# //#GPT: leave unlabelled metal rigid, allow a soft slot even on a single-material AI mesh.
# //#GPT: the generator also calls the main fabric panel "plate" on clothing.
static func soft(kind: String, label: String) -> bool:
	if kind in ["trousers","undercloth"] and label.to_lower().begins_with(kind + "_") and label.to_lower().ends_with("_plate"):
		return true
	var tag := label.to_lower().get_slice("_",label.count("_"))
	return tag in ["mail","cloth","fabric","leather","strap"] or (kind in FABRIC and tag not in ["plate","metal","steel","buckle"])

# //#GPT: sample each higher layer once at rest, including hidden pieces for later toggles.
static func install(worn: Dictionary, sk: Skeleton3D) -> void:
	if not sk: return
	var parts := []
	for group in worn.values():
		for mi in group:
			if mi.mesh and mi.skin and mi.has_meta("sf3d_layer"):
				parts.append(mi)
	for mi in parts:
		var kind := str(mi.get_meta("sf3d_kind"))
		if kind not in ARMS and kind not in LEGS: continue
		var node := new()
		node.part = mi
		node.rig = sk
		node.h = E._height(sk)
		for s in mi.mesh.get_surface_count():
			var m = mi.mesh.surface_get_material(s)
			var sm := mi.get_surface_override_material(s) as ShaderMaterial
			if not m or not sm or not sm.shader or not soft(kind,m.resource_name): continue
			var key := "void vertex() {"
			if not sm.shader.code.contains(key): continue
			var sh := Shader.new()
			sh.code = sm.shader.code.replace(key,PATCH + key + "\n for(int k=0;k<8;k++){ fit_joint(VERTEX,NORMAL,k); }\n")
			sm.shader = sh
			node.surfaces.append(sm)
		if node.surfaces.is_empty():
			node.free()
			continue
		mi.add_child(node)
		node.setup(parts,kind)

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
		other.visibility_changed.connect(update_pose)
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
