extends Node
## A short rounded cylinder around the worn helmet's lower rim, in head space.
const E = preload("sf3d_equip.gd")
const PATCH = """
uniform bool sf_helmet_pad;
uniform mat4 sf_helmet_local;
uniform vec4 sf_helmet_size;
void clear_helmet(inout vec3 p) {
    if (sf_helmet_size.w<=0.0) return;
    vec3 q = (sf_helmet_local * vec4(p,1.0)).xyz;
    vec3 r = sf_helmet_size.xyz;
    vec2 radial = q.xz / r.xz;
    float scale = length(radial);
    if (q.y>r.y || (!sf_helmet_pad && (scale>1.16 || q.y< -1.2*r.y))) return;
    float flank = (scale-1.0)*min(r.x,r.z);
    float base = -q.y-r.y;
    float soft = sf_helmet_size.w;
    float width = sf_helmet_pad ? soft * (9.0/7.0) : soft;
    if (sf_helmet_pad && max(flank,base)>=soft/4.2) return;
    float blend = smoothstep(-width,width,flank-base);
    vec2 normal = radial/r.xz;
    vec2 side = normal / max(length(normal),0.0001);
    vec3 dir = mix(vec3(0.,-1.,0.),vec3(side.x,0.,side.y),blend);
    float depth = soft*0.25 - max(flank,base);
    // Keep the diagonal travel at the helmet rim. Limit the extra reach to deep contacts.
    if (sf_helmet_pad) {
        dir /= max(length(dir),0.0001);
        depth = soft*(1.6/7.0) - 0.96*max(flank,base);
    }
    float amount = clamp(depth,0.,soft)*(1.-smoothstep(0.65,1.,q.y/r.y));
    p += inverse(mat3(sf_helmet_local))*(dir*amount);
}
"""
var rig: Skeleton3D
var head: int
var helmets := []
var targets := []

# //#GPT: Keep the helmet response of rigid torso pieces independent of the shoulder rim.
static func attach(room, worn: Dictionary, sk: Skeleton3D) -> void:
	if not sk: return
	var id := E._bone_named(sk,"head")
	if id<0: return
	var driver := new()
	driver.rig=sk
	driver.head=id
	var h := E._height(sk)
	for group in worn.values():
		var box := AABB()
		var helmet: MeshInstance3D
		for mi in group:
			if not mi.mesh or mi.get_meta("sf3d_kind","")!="helmet": continue
			var tr := E._relative(sk,mi)
			var bounds: AABB = tr * mi.mesh.get_aabb()
			box = box.merge(bounds) if helmet else bounds
			helmet=mi
		if not helmet: continue
		var r := box.size*.5
		if minf(minf(r.x,r.z),r.y)<.012*h or r.length()>.28*h: continue
		driver.helmets.append([helmet, box.get_center(), r + Vector3.ONE*.004*h])
	if driver.helmets.is_empty():
		driver.free()
		return
	for group in worn.values():
		for mi in group:
			var kind = mi.get_meta("sf3d_kind","")
			if not mi.mesh or kind not in ["pauldron","cuirass","hauberk","gorget"]: continue
			var mats := []
			for s in mi.mesh.get_surface_count():
				var sm := mi.get_surface_override_material(s) as ShaderMaterial
				var key := "vec4 v = MODELVIEW_MATRIX * vec4(VERTEX"
				if not sm or not sm.shader or not sm.shader.code.contains(key): continue
				if sm.shader.code.contains("uniform mat4 sf_helmet_local"): continue
				var shader := Shader.new()
				shader.code = sm.shader.code.replace("void vertex() {",PATCH+"void vertex() {").replace(key,"clear_helmet(VERTEX);\n "+key)
				sm.shader=shader
				sm.set_shader_parameter("sf_helmet_pad",kind=="pauldron")
				mats.append(sm)
			if not mats.is_empty(): driver.targets.append([mi,mats,h*(.070 if kind=="pauldron" else .019)])
	room.add_child(driver)
	sk.skeleton_updated.connect(driver.update_pose)
	for entry in driver.helmets: entry[0].visibility_changed.connect(driver.update_pose)
	driver.update_pose()

# //#GPT: Re-evaluate from the current bone pose. Removing the helmet releases the collar.
func update_pose() -> void:
	if not is_inside_tree() or not rig.is_inside_tree(): return
	var frame := rig.get_bone_global_pose(head)*rig.get_bone_global_rest(head).affine_inverse()
	var r := Vector3.ZERO
	for item in helmets:
		if is_instance_valid(item[0]) and item[0].is_visible_in_tree():
			frame.origin=frame*item[1]
			r=item[2]
			break
	var local := (rig.global_transform*frame).affine_inverse()
	for entry in targets:
		if not is_instance_valid(entry[0]): continue
		var tr: Transform3D = local*entry[0].global_transform
		for mat in entry[1]:
			mat.set_shader_parameter("sf_helmet_local",tr)
			mat.set_shader_parameter("sf_helmet_size",Vector4(r.x,r.y,r.z,entry[2] if r.x>0 else 0.0))
