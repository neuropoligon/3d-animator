extends Node
## A short capsule follows each upper arm. The flexible shoulder panels slide over it after skinning.
const Equip = preload("res://sf3d_equip.gd")
var sk: Skeleton3D
var piece: MeshInstance3D
var arms: Array = []
var spine := -1
var mats: Array[ShaderMaterial] = []

const CONTACT := """
uniform vec4 arm_left;
uniform vec4 arm_right;
uniform vec3 elbow_left;
uniform vec3 elbow_right;
uniform vec3 chest_origin;
uniform vec3 torso_up;
uniform float mail_panel;

void bend_panel(inout vec3 p, inout vec3 n, vec4 arm, vec3 elbow) {
	float r = arm.w;
	if (r <= 0.0) return;
	vec3 axis = elbow - arm.xyz;
	float len = max(length(axis), 1e-6);
	axis /= len;
	// Follow the rising crease under the arm with a gradual falloff into the chest.
	vec3 up = torso_up;
	vec3 lateral_axis = arm.xyz - chest_origin;
	lateral_axis -= up * dot(lateral_axis, up);
	float span = max(length(lateral_axis), 1e-6);
	lateral_axis /= span;
	vec3 local = p-arm.xyz;
	float height = dot(local,up)/r;
	float side = dot(p-chest_origin,lateral_axis)/span;
	float deep = abs(dot(local,cross(lateral_axis,up)))/r;
	float lift = smoothstep(0.08,0.87,dot(axis,up));
	float zone = smoothstep(-3.48,-1.80,height)*(1.0-smoothstep(-1.56,-0.27,height));
	zone *= smoothstep(0.48,0.88,side)*(1.0-smoothstep(0.39,1.14,deep));
	p += (up*0.45+lateral_axis*0.23)*(r*lift*zone*mail_panel);
	float raw = dot(p-arm.xyz,axis);
	float t = clamp(raw/len,0.0,0.70);
	vec3 mid = arm.xyz + axis*(t*len);
	vec3 d = p-mid;
	float radius = r*(1.0-0.23*t);
	float dist = length(d);
	if (dist >= 1.32*radius) return;
	vec3 inside = chest_origin - arm.xyz;
	inside /= max(length(inside),1e-6);
	// A raised arm folds the entire strap toward the torso. A radial push alone
	// sends neighbouring points on opposite sides of the axis in opposite directions.
	vec3 across = inside - axis*dot(inside,axis);
	float lateral = length(across);
	vec3 inward = across/max(lateral,0.001);
	float bend = smoothstep(0.42,0.94,lateral)*smoothstep(-0.75,0.12,raw/radius);
	float radial = dist/radius;
	float bias = bend*(1.0-smoothstep(0.35,1.35,radial));
	vec3 base = d + inward*(bias*radius*0.26);
	vec3 dir = base/max(length(base),1e-6);
	float gap = 1.0-radial;
	float push = (gap+sqrt(gap*gap+0.026))*0.5;
	float fade = 1.0-smoothstep(1.0,1.32,radial);
	vec3 target = dir*(dist+radius*push);
	p += (target-d)*fade;
	n = normalize(mix(n, dir * (dot(n,dir)<0.0 ? -1.0 : 1.0), clamp(push*1.6,0.0,0.6)));
}
"""

# //#GPT: carry the upper arch on the clavicle and leave its foot on the breastplate.
static func carry(mi: MeshInstance3D, skeleton: Skeleton3D, panels: Array[ShaderMaterial]) -> void:
	var left := Equip._bone_named(skeleton, "leftshoulder")
	var right := Equip._bone_named(skeleton, "rightshoulder")
	var arm := Equip._bone_named(skeleton, "leftarm")
	if left < 0 or right < 0 or arm < 0 or mi.mesh.get_blend_shape_count():
		return
	var tr := Equip._relative(skeleton, mi)
	var h := Equip._height(skeleton)
	var joint := skeleton.get_bone_global_rest(arm).origin
	var centre := (skeleton.get_bone_global_rest(left).origin + skeleton.get_bone_global_rest(right).origin)*0.5
	var src := mi.mesh
	var dst := ArrayMesh.new()
	for s in src.get_surface_count():
		var a := src.surface_get_arrays(s)
		var mat := src.surface_get_material(s)
		if mi.get_surface_override_material(s) in panels and a[Mesh.ARRAY_BONES] != null:
			var v: PackedVector3Array = a[Mesh.ARRAY_VERTEX]
			for i in v.size():
				var p := tr*v[i]
				var upper := smoothstep(-0.032,0.030,(p.y-joint.y)/h)
				var side := smoothstep(0.018,0.072,absf(p.x-centre.x)/h)
				var weight := upper*side*0.85
				if weight < 0.001: continue
				var name := skeleton.get_bone_name(left if (p.x-centre.x)*(joint.x-centre.x)>0.0 else right)
				Equip._blend_weights(skeleton,mi,a,i,[PackedStringArray([name]),PackedFloat32Array([1.0])],weight)
		dst.add_surface_from_arrays(src.surface_get_primitive_type(s),a,[],{},src.surface_get_format(s) & Mesh.ARRAY_FLAG_USE_8_BONE_WEIGHTS)
		dst.surface_set_material(s,mat)
		if src is ArrayMesh:
			dst.surface_set_name(s,src.surface_get_name(s))
	mi.mesh=dst

# //#GPT: use separate shader resources so only the selected mail and its leather move.
static func attach(mi: MeshInstance3D, skeleton: Skeleton3D) -> void:
	if mi.get_meta("sf3d_kind", "") != "cuirass" or mi.mesh == null or not skeleton or not mi.skin:
		return
	var node := new()
	node.sk = skeleton
	node.piece = mi
	node.spine = Equip._bone_named(skeleton, "spine")
	for side in ["left","right"]:
		var shoulder := Equip._bone_named(skeleton, side+"arm")
		var elbow := Equip._bone_named(skeleton, side+"forearm")
		if shoulder < 0 or elbow < 0:
			node.free()
			return
		node.arms.append([shoulder, elbow])
	for s in mi.mesh.get_surface_count():
		var mat := mi.mesh.surface_get_material(s)
		var sm := mi.get_surface_override_material(s) as ShaderMaterial
		if not mat or not sm or not sm.shader or not sm.shader.code.contains("void vertex() {"):
			continue
		var label := mat.resource_name.to_lower()
		if not (label.ends_with("_mail") or label.ends_with("_strap") or label.ends_with("_detail")):
			continue
		var sh := Shader.new()
		sh.code = sm.shader.code.replace("void vertex() {", CONTACT + """
void vertex() {
	bend_panel(VERTEX, NORMAL, arm_left, elbow_left);
	bend_panel(VERTEX, NORMAL, arm_right, elbow_right);
""")
		sm.shader = sh
		sm.set_shader_parameter("mail_panel",1.0 if label.ends_with("_mail") else 0.0)
		node.mats.append(sm)
	if node.mats.is_empty():
		node.free()
		return
	carry(mi,skeleton,node.mats)
	mi.add_child(node)
	skeleton.skeleton_updated.connect(node.update_pose)
	node.update_pose()

# //#GPT: measure arm elevation relative to the moving torso for the mail crease.
func update_pose() -> void:
	var tr := piece.global_transform.affine_inverse() * sk.global_transform
	var values := []
	var centre := Vector3.ZERO
	for pair in arms:
		var a: Vector3 = tr * sk.get_bone_global_pose(pair[0]).origin
		var b: Vector3 = tr * sk.get_bone_global_pose(pair[1]).origin
		centre += 0.5*a
		values.append([a,b])
	var chest: Vector3 = tr * sk.get_bone_global_pose(spine).origin if spine >= 0 else centre
	var up := (centre-chest).normalized()
	for i in 2:
		var a: Vector3 = values[i][0]
		var b: Vector3 = values[i][1]
		var raised := smoothstep(0.10,0.80,(b-a).normalized().dot(up))
		var radius := a.distance_to(b)*lerpf(0.352,0.401,raised)
		for mat in mats:
			mat.set_shader_parameter("arm_left" if i==0 else "arm_right", Vector4(a.x,a.y,a.z,radius))
			mat.set_shader_parameter("elbow_left" if i==0 else "elbow_right",values[i][1])
			if i==0:
				mat.set_shader_parameter("chest_origin",centre)
				mat.set_shader_parameter("torso_up",up)
