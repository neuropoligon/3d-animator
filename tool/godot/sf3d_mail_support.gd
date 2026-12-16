extends RefCounted
## Upper thigh plates below the mail. Each leg uses its own measured section.
const E = preload("res://sf3d_equip.gd")
const PATCH = """
uniform vec4 mail_start_0;
uniform vec4 mail_end_0;
uniform vec4 mail_start_1;
uniform vec4 mail_end_1;
vec3 plate_contact(vec3 p, vec4 a, vec4 b) {
	if (a.w <= 0.0) return vec3(0.0);
	vec3 axis = b.xyz-a.xyz;
	float t = dot(p-a.xyz,axis)/max(dot(axis,axis),1e-10);
	float band = smoothstep(b.w-0.09,b.w+0.02,t)*(1.0-smoothstep(0.48,0.65,t));
	vec3 delta = p-(a.xyz+axis*t);
	float r = length(delta);
	float wrap = 1.0-smoothstep(0.08,0.25,b.w);
	band = mix(band,smoothstep(-0.2,0.0,t)*(1.0-smoothstep(0.52,0.78,t)),wrap);
	float lift = clamp(a.w-r,0.0,mix(0.075,0.32,wrap)*a.w);
	return delta/max(r,1e-6)*lift*band*mix(smoothstep(0.6,0.9,r/a.w),smoothstep(0.38,0.68,r/a.w),wrap);
}
void support_mail(inout vec3 p) {
	vec3 l = plate_contact(p,mail_start_0,mail_end_0);
	vec3 r = plate_contact(p,mail_start_1,mail_end_1);
	p += l+r;
}
"""

var plates := [[],[]]

# //#GPT: Sample the upper half of the actual plate. Skip spikes and the opposite limb.
func bind(driver, parts: Array) -> void:
	var sk: Skeleton3D = driver.rig
	for mi in parts:
		if mi.get_meta("sf3d_kind") != "cuisse" or mi.get_meta("sf3d_layer") >= driver.part.get_meta("sf3d_layer"): continue
		var tr := E._relative(sk,mi)
		var points := PackedVector3Array()
		for s in mi.mesh.get_surface_count():
			points.append_array(tr * (mi.mesh.surface_get_arrays(s)[Mesh.ARRAY_VERTEX] as PackedVector3Array))
		for i in 2:
			var hip := sk.get_bone_global_rest(driver.thighs[i]).origin
			var axis := sk.get_bone_global_rest(driver.knees[i]).origin-hip
			var other := sk.get_bone_global_rest(driver.thighs[1-i]).origin
			if axis.length_squared() < 0.000001: continue
			var radial := PackedVector3Array()
			var radii := PackedFloat32Array()
			var depths := PackedFloat32Array()
			for p in points:
				if p.distance_squared_to(hip) >= p.distance_squared_to(other): continue
				var t := (p-hip).dot(axis)/axis.length_squared()
				if t < 0.0 or t > 0.55: continue
				var r := p.distance_to(hip+axis*t)
				if r < 0.05*axis.length() or r > 0.55*axis.length(): continue
				radial.append(p-hip-axis*t)
				radii.append(r)
				depths.append(t)
			if radii.size() < 12: continue
			radii.sort()
			depths.sort()
			var edge := depths[int(depths.size()*0.03)]
			var wrap := 1.0-smoothstep(0.08,0.25,edge)
			var box := AABB(radial[0],Vector3.ZERO)
			for v in radial: box = box.expand(v)
			var offset := box.get_center()*wrap
			var centered := PackedFloat32Array()
			for v in radial: centered.append(v.distance_to(offset))
			centered.sort()
			var radius := lerpf(radii[int(radii.size()*0.85)],centered[int(centered.size()*0.97)]*1.03,wrap)
			var local := sk.get_bone_global_rest(driver.thighs[i]).basis.inverse()*offset
			plates[i].append([mi,radius,edge,local])
		mi.visibility_changed.connect(driver.update_hem)

# //#GPT: Bind contacts in the skinned mesh frame. No visible plate means zero displacement.
func update(driver) -> void:
	var sk: Skeleton3D = driver.rig
	var tr: Transform3D = driver.part.global_transform.affine_inverse()*sk.global_transform
	for i in 2:
		var hip := tr*sk.get_bone_global_pose(driver.thighs[i]).origin
		var knee := tr*sk.get_bone_global_pose(driver.knees[i]).origin
		var radius := 0.0
		var edge := 0.0
		var shift := Vector3.ZERO
		for row in plates[i]:
			if is_instance_valid(row[0]) and row[0].visible and row[1] > radius:
				radius = row[1]
				edge = row[2]
				shift = tr.basis*sk.get_bone_global_pose(driver.thighs[i]).basis*row[3]
		hip += shift
		knee += shift
		radius *= absf(tr.basis.get_scale().x)
		for mat in driver.mail_materials:
			mat.set_shader_parameter("mail_start_"+str(i),Vector4(hip.x,hip.y,hip.z,radius))
			mat.set_shader_parameter("mail_end_"+str(i),Vector4(knee.x,knee.y,knee.z,edge))
