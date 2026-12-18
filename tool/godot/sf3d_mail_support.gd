extends RefCounted
## Upper thigh plates below the mail. Each leg uses its own measured section.
const E = preload("res://sf3d_equip.gd")
# //#GPT: Rotate the lower front around the belt separately for each thigh. Leave the back hanging.
const DRAPE = """
uniform mat4 hem_frame;
uniform vec3 hem_bend;
uniform vec2 hem_lag;
uniform vec3 hem_down;
uniform vec3 hem_left;
uniform vec3 hem_right;
uniform vec3 hem_left_axis;
uniform vec3 hem_right_axis;
uniform float hem_swing;

// //#GPT: Front support for each leg at the current cloth height. Bridge
// the two legs instead of letting the centre slip between them.
float thigh_front(vec3 p, vec3 hip, vec3 axis) {
	float t = clamp((hip.y-p.y)/max(-axis.y,.10),0.,.87);
	vec3 mid = hip+t*axis;
	float dx = abs(p.x-mid.x);
	return mid.z+.49-.17*dx*dx-.12*smoothstep(.36,.72,dx);
}
// //#GPT: Ease into thigh contact across the side rows.
float hanging_shift(vec3 p) {
	float edge = smoothstep(.075,.84,-p.y)*smoothstep(.08,.47,p.z);
	float left = thigh_front(p,hem_left,hem_left_axis);
	float right = thigh_front(p,hem_right,hem_right_axis);
	float floor_z = .5*(left+right+length(vec2(left-right,.035)));
	float room = max(p.z-floor_z,0.);
	// Gather spare width into shallow vertical folds. Soft saturation
	// leaves the inner and outer faces distinct at contact.
	float phase = 19.*p.x+1.6*p.y+hem_swing;
	float pull = edge*max(.0,.115-.55*hem_swing+.022*cos(phase));
	float shift = min(room,pull);
	shift*=1.-.16*shift/max(max(room,pull),.0001);
	// The existing seated-pose wrap owns the cloth once the knee is high.
	float release = 1.-smoothstep(.23,.53,max(hem_bend.x,hem_bend.y));
	float contact = clamp((floor_z+.01-p.z)*.78,0.,.088);
	contact*=smoothstep(-.15,.45,p.z)*smoothstep(.06,.45,-p.y);
	return (shift-contact)*release;
}
// //#GPT: Trade lateral travel for hem lift so wide strides do not stretch the rings.
vec2 carry_side(vec3 p) {
	float side = sign(p.x);
	vec3 hip = side>0. ? hem_left : hem_right;
	vec3 axis = side>0. ? hem_left_axis : hem_right_axis;
	float t = clamp((hip.y-p.y)/max(-axis.y,.1),0.,.87);
	float room = side*(p.x-hip.x-t*axis.x)-.245;
	float free = smoothstep(.16,.88,-p.y)*(1.-smoothstep(.23,.53,max(hem_bend.x,hem_bend.y)));
	float fold = .092+.024*sin(p.z*18.+p.y*1.7);
	// A splayed thigh carries its own side of the skirt laterally.
	// Keep the opposite side free and the top row attached to the belt.
	float spread = smoothstep(0.,.82,abs(p.x))*clamp(side*t*axis.x+.03,0.,.27);
	spread *= smoothstep(.10,.24,-p.y);
	spread *= .94*smoothstep(.08,.30,side*axis.x);
	spread *= 1.-smoothstep(.23,.53,max(hem_bend.x,hem_bend.y));
	float travel = spread-free*min(fold,.68*max(0.,room));
	// //#GPT: Bridge the hip crease before the lower rows follow the thigh.
	// Use the remaining clearance after lateral carry so the two lifts do not stack.
	float hip_band = smoothstep(-.70,-.31,p.y)*(1.-smoothstep(-.05,.24,p.y));
	hip_band *= smoothstep(.28,.50,abs(p.x))*(1.-smoothstep(.11,.55,abs(p.z-hip.z*.5)));
	float gap = abs(hip.x)+.225-abs(p.x)-travel;
	travel += hip_band*clamp(.65*gap,0.,.062);
	vec2 carry = vec2(side*travel,.50*spread);
	// //#GPT: The seated wrap suppresses spread on both sides. Restore the
	// outward rotation of each free thigh, without pulling the other leg.
	float wrap = smoothstep(.23,.53,max(hem_bend.x,hem_bend.y));
	float flex = side>0. ? hem_bend.x : hem_bend.y;
	float outward = atan(max(0.,side*axis.x),max(.10,-axis.y));
	if (wrap>0. && outward>0. && flex<.97) {
		vec2 point = p.xy+carry;
		// Keep the waist under the belt pouch. Only a raised knee needs
		// the rotation to reach the crease itself.
		float pin = 1.-smoothstep(.10,.43,flex);
		float weight = smoothstep(.29*pin,.49+.13*pin,-point.y)*smoothstep(0.,.99,abs(point.x));
		float angle = .82*min(outward,.58)*weight*wrap*(1.-smoothstep(.61,.97,flex));
		vec2 arm = vec2(abs(point.x)-.46,point.y+.105);
		vec2 turn = (cos(angle)-1.)*arm+sin(angle)*vec2(-arm.y,arm.x);
		carry += vec2(side*turn.x,turn.y);
	}
	return carry;
}
// //#GPT: Seat the upper skirt over the trouser rise in pelvis-width units.
// Leave the lower rim free and ease tangential strain only on low steps.
vec3 mail_ease(vec3 p, float low_step) {
	float u = abs(p.x), h = -p.y;
	float band = smoothstep(-.12,.33,h)*(1.-smoothstep(.63,1.08,h));
	float rear = smoothstep(-.23,.20,-p.z)*(1.-smoothstep(.32,.68,u));
	float front = smoothstep(-.04,.38,p.z)*(1.-smoothstep(.21,.65,u));
	float depth = band*(front*clamp((.75-p.z)*.58,0.,.069)
		-rear*clamp((.405+p.z)*.58,0.,.061));
	float hip = smoothstep(.2,.52,u)*(1.-smoothstep(.62,.85,u))
		*(1.-smoothstep(.01,.32,p.z))*smoothstep(-.04,.15,h)*(1.-smoothstep(.30,.50,h));
	float side = low_step*smoothstep(.53,.93,u)*smoothstep(-.08,.38,h)*(1.-smoothstep(.55,.82,h));
	// //#GPT: Ease the flanks during lateral knee lift without moving the bottom row.
	float lateral = (1.-low_step)*smoothstep(.35,.91,u)*smoothstep(-.15,.42,h)*(1.-smoothstep(.50,.75,h));
	depth -= .13*lateral*clamp(p.z-.06,-.27,.27);
	return vec3(sign(p.x)*(.005*side+.022*hip),0.,
		depth-.24*side*clamp(p.z-.20,-.27,.27));
}
// //#GPT: Distribute twist between legs and rotate normals with the lifted edge.
void drape_mail(inout vec3 p, inout vec3 n) {
	if (hem_bend.z <= 0.0) return;
	vec3 q = (hem_frame * vec4(p,1.0)).xyz / hem_bend.z;
	if (q.y > 0.36 || q.y < -2.0) return;
	float across = smoothstep(-.60,.60,q.x);
	float flex = mix(hem_bend.y,hem_bend.x,across);
	float panel = smoothstep(-.95,.49,q.z);
	float slack = 1.0-smoothstep(-0.37,0.39,q.y);
	float lag = mix(hem_lag.y,hem_lag.x,across);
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
	vec3 normal = local*n;
	normal.y -= dot(normal,ridge)*17.0*amplitude*cos(phase);
	normal.yz = bend*normal.yz;
	// //#GPT: Gravity acts on free mail below the hip, after knee lift.
	vec3 bent = q+vec3(gather,move)+drop+ripple;
	if (bent.y<-.015 && bent.z>-.15) {
		float pull = hanging_shift(bent);
		if (abs(pull)>.00001) {
			vec2 slope = vec2(hanging_shift(bent+vec3(.006,0.,0.)),hanging_shift(bent+vec3(0.,.006,0.)));
			normal.xy += normal.z*clamp((slope-vec2(pull))/.006,vec2(-.8),vec2(.8));
			bent.z-=pull;
			bent.y-=.13*max(0.,pull);
		}
	}
	if (bent.y<.24) {
		vec2 carry = carry_side(bent);
		vec3 tx = vec3(1.,0.,0.)+vec3((carry_side(bent+vec3(.006,0.,0.))-carry)/.006,0.);
		vec3 ty = vec3(0.,1.,0.)+vec3((carry_side(bent+vec3(0.,.006,0.))-carry)/.006,0.);
		vec3 tz = vec3(0.,0.,1.)+vec3((carry_side(bent+vec3(0.,0.,.006))-carry)/.006,0.);
		vec3 tilted = normal.x*cross(ty,tz)+normal.y*cross(tz,tx)+normal.z*cross(tx,ty);
		if (dot(tilted,tilted)>.000001) normal = tilted;
		bent.xy+=carry;
	}
	// //#GPT: The front flap pivots with an inward knee, the rear with a
	// trailing leg. Keep both corrections away from the belt and centre seam.
	if (bent.y<.12) {
		float side = sign(bent.x);
		vec3 axis = side>0. ? hem_left_axis : hem_right_axis;
		float knee = side>0. ? hem_bend.x : hem_bend.y;
		float reach = max(0.,atan(-axis.z,max(.10,-axis.y))-.16);
		float tilt = min(.40,reach)*smoothstep(-.29,.29,-bent.z)
			*smoothstep(-.12,.40,-bent.y)*smoothstep(0.,.52,abs(bent.x));
		if (tilt>0.) {
			float ct = cos(tilt), st = sin(tilt);
			mat2 swing = mat2(vec2(ct,st),vec2(-st,ct));
			vec2 hinge = vec2(-.09,-.26);
			bent.yz = hinge+swing*(bent.yz-hinge);
			normal.yz = swing*normal.yz;
		}
		float inward = smoothstep(.28,.65,knee)*smoothstep(.05,.24,-side*axis.x);
		float front = smoothstep(.18,.69,bent.z)*smoothstep(.10,.58,-bent.y);
		float inner = (1.-smoothstep(.26,.65,abs(bent.x)))*smoothstep(0.,.18,abs(bent.x));
		bent.yz += vec2(.036,.090)*inward*front*inner;
	}
	if (bent.y<.16) {
		float low_step = 1.-smoothstep(.2856,.462,max(hem_bend.x,hem_bend.y));
		vec3 ease = mail_ease(bent,low_step);
		vec3 tx = vec3(1.,0.,0.)+(mail_ease(bent+vec3(.006,0.,0.),low_step)-ease)/.006;
		vec3 ty = vec3(0.,1.,0.)+(mail_ease(bent+vec3(0.,.006,0.),low_step)-ease)/.006;
		vec3 tz = vec3(0.,0.,1.)+(mail_ease(bent+vec3(0.,0.,.006),low_step)-ease)/.006;
		vec3 tilted = normal.x*cross(ty,tz)+normal.y*cross(tz,tx)+normal.z*cross(tx,ty);
		if (dot(tilted,tilted)>.000001) normal = tilted;
		bent+=ease;
	}
	p+=back*(bent-q)*hem_bend.z;
	n = normalize(back*normal);
}
"""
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

var swing := 0.0
var velocity := 0.0
var last_time := -1.0
var last_clip := ""
var last_target := 0.0

# //#GPT: Heavy, damped return in the pelvis frame. Seeking, pausing
# and wardrobe changes must not integrate a second step or retain old lag.
func follow(target: float, clip: String, now: float) -> float:
	var dt := now-last_time
	if last_time<0 or now<0 or clip!=last_clip or dt<0 or dt>.12 or (is_zero_approx(dt) and not is_equal_approx(target,last_target)):
		swing=target
		velocity=0.0
	elif dt>.000001:
		var steps := ceili(dt*120.0)
		var step := dt/steps
		for i in steps:
			var goal := lerpf(last_target,target,float(i+1)/steps)
			velocity+=((goal-swing)*225.0-velocity*25.0)*step
			swing+=velocity*step
		swing=clampf(swing,target-.16,target+.16)
	last_time=now
	last_target=target
	last_clip=clip
	return swing

# //#GPT: Convert leg segments into the same local space used by drape_mail.
func drive_hem(driver, frame: Transform3D, origin: Vector3, down: Vector3) -> void:
	var sk: Skeleton3D=driver.rig
	var gravity := follow(down.z,driver.hem_clip,driver.hem_time)
	for i in 2:
		var hip := sk.get_bone_global_pose(driver.thighs[i]).origin
		var knee := sk.get_bone_global_pose(driver.knees[i]).origin
		var name := "hem_left" if i==0 else "hem_right"
		for mat in driver.mail_materials:
			mat.set_shader_parameter(name,(frame*hip-origin)/driver.span)
			mat.set_shader_parameter(name+"_axis",frame.basis*(knee-hip)/driver.span)
			if i==0: mat.set_shader_parameter("hem_swing",gravity)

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
