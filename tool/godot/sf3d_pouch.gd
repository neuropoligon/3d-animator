extends RefCounted
## Pendulum per attachment. All islands at that anchor share one rotation.
const N := 32
const PATCH = """
uniform vec4 pouch_pivot[32];
uniform vec4 pouch_rotation[32];
void swing_pouch(inout vec3 p, inout vec3 n, inout vec3 t, vec2 tag) {
	if (tag.y < 1.5) return;
	int k = int(round(fract(tag.x)*32.0))%32;
	vec4 pivot = pouch_pivot[k];
	if (pivot.w < 0.5) return;
	vec4 q = pouch_rotation[k];
	vec3 v = p-pivot.xyz;
	p += 2.0*cross(q.xyz,cross(q.xyz,v)+q.w*v);
	n += 2.0*cross(q.xyz,cross(q.xyz,n)+q.w*n);
	t += 2.0*cross(q.xyz,cross(q.xyz,t)+q.w*t);
}
"""

var anchors := {}
var pivots := PackedVector4Array()
var rotations := PackedVector4Array()
var last_time := -1.0
var last_clip := ""

# //#GPT: Recover the exact leather sample selected when re-seating the pouch.
func prepare(driver, samples: Dictionary, mounts: Dictionary, ax: Dictionary) -> void:
	anchors.clear()
	pivots.resize(N)
	rotations.resize(N)
	pivots.fill(Vector4.ZERO)
	rotations.fill(Vector4(0,0,0,1))
	last_time = -1.0
	for k in mounts:
		var near := INF
		var point := []
		for row in samples.get(k,[]):
			if row[4] != mounts[k].phase or not row[5]: continue
			var distance: float = row[3].distance_squared_to(mounts[k].centre/mounts[k].count)
			if distance < near:
				near = distance
				point = row
		if point.is_empty(): continue
		var links: Array = driver.binding(driver.belt,point[1],point[2])
		if links.is_empty(): continue
		var c: Vector3 = point[0]
		var normal: Vector3 = ax.p1*cos(c.y)+ax.p2*sin(c.y)
		var inverse := (driver.belt.transform as Transform3D).basis.inverse()
		var length := clampf(sqrt(near),45.0*ax.mm,150.0*ax.mm)
		anchors[k] = {"skin":links,"point":point[3],"up":inverse*ax.u,"out":inverse*normal,
			"phase":point[4],"length":length,"angle":Vector2.ZERO,"speed":Vector2.ZERO,
			"prev":Vector3.ZERO,"velocity":Vector3.ZERO,"warm":false}

# //#GPT: Integrate a damped pendulum with bounded substeps. No impulse across seeks or clip changes.
func step(state: Dictionary, pos: Vector3, up: Vector3, outward: Vector3, gravity: float, dt: float, reset: bool) -> Quaternion:
	var tangent := up.cross(outward).normalized()
	if reset or pos.distance_to(state.prev)>state.length*2.0:
		state.prev = pos
		state.velocity = Vector3.ZERO
		state.angle = Vector2.ZERO
		state.speed = Vector2.ZERO
		state.warm = false
	elif dt > 0.00001:
		var velocity: Vector3 = (pos-state.prev)/dt
		var acceleration: Vector3 = (velocity-state.velocity)/dt if state.warm else Vector3.ZERO
		state.prev = pos
		state.velocity = velocity
		state.warm = true
		var load_dir := Vector3.DOWN*0.55 - acceleration.limit_length(gravity*2.0)*(0.32/gravity)
		var target := Vector2(clampf(load_dir.dot(tangent),-0.32,0.32),clampf(load_dir.dot(outward),0.0,0.18))
		var omega := clampf(sqrt(gravity/state.length),8.0,14.0)
		var steps := maxi(1,ceili(dt*120.0))
		var h := dt/steps
		for i in steps:
			state.speed += ((target-state.angle)*omega*omega-state.speed*(1.1*omega))*h
			state.angle += state.speed*h
			state.angle.x = clampf(state.angle.x,-0.28,0.28)
			state.angle.y = clampf(state.angle.y,0.0,0.16)
	return Quaternion(outward,state.angle.x)*Quaternion(tangent,-state.angle.y)

# //#GPT: Pivot about the strap before the shared ring offset is applied by the vertex shader.
func drive(driver, offsets: PackedVector3Array) -> void:
	if pivots.is_empty(): return
	var player: AnimationPlayer = driver.animation
	var valid := is_instance_valid(player) and player.assigned_animation != &""
	var clip := String(player.assigned_animation) if valid else ""
	var time := player.current_animation_position if valid else 0.0
	var dt := time-last_time
	# Continue through natural loop boundaries. A scrub or a non-looping restart resets.
	if valid and clip == last_clip and dt < 0 and player.is_playing():
		var length := player.current_animation_length
		if length > 0.1 and dt+length <= 0.1 and player.get_animation(clip).loop_mode == Animation.LOOP_LINEAR:
			dt += length
	var reset := not valid or last_time < 0.0 or clip != last_clip or dt < -0.00001 or dt > 0.1
	if valid and not player.is_playing() and absf(dt)>0.00001: reset = true
	last_clip = clip
	last_time = time
	for k in anchors:
		var state: Dictionary = anchors[k]
		var tr: Transform3D = driver.belt.transform.affine_inverse()*driver.pose(state.skin)
		var centre: Vector3 = tr*state.point
		var a: float = state.phase*N
		var shift := offsets[int(a)%N].lerp(offsets[(int(a)+1)%N],a-floorf(a))
		var up: Vector3 = (tr.basis*state.up).normalized()
		var normal: Vector3 = (tr.basis*state.out).slide(up).normalized()
		if normal.is_zero_approx() or up.is_zero_approx(): continue
		var q := step(state,centre+shift,up,normal,9810.0*driver.band.mm,dt,reset)
		pivots[k] = Vector4(centre.x,centre.y,centre.z,1)
		rotations[k] = Vector4(q.x,q.y,q.z,q.w)
	for mat in driver.materials:
		mat.set_shader_parameter("pouch_pivot",pivots)
		mat.set_shader_parameter("pouch_rotation",rotations)
