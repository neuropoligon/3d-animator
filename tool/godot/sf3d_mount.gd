extends RefCounted

# //#GPT: Seat a single lateral bag behind the arm swing. Keep the hardware
# together and use an actual leather vertex rather than a free-space pivot.
static func seat(ax: Dictionary, points: PackedVector3Array, candidates: Array, dirs: PackedVector3Array, moves: PackedFloat32Array, mount: Array, gauntlets: bool) -> void:
	var up: Vector3 = ax.u
	var origin: Vector3 = ax.a
	var k: int = mount[1]
	var pivot := points[k]+dirs[k]*moves[k]
	var centre: Vector3 = mount[0]+mount[2]
	var radial := (centre-origin).slide(up).normalized()
	var angle := atan2(radial.dot(ax.p2),radial.dot(ax.p1))
	if absf(angle)<deg_to_rad(58) or absf(angle)>deg_to_rad(138 if gauntlets else 122): return
	# A forward overhang on a deep glove needs more space than a rear-hung flap.
	var lead := (centre-pivot).dot(up.cross(radial))*signf(angle)
	var inset := smoothstep(0.0,45.0*ax.mm,lead) if gauntlets else 0.0
	var rotation := Basis(up,signf(angle)*deg_to_rad(42.0-26.0*inset)-angle)
	var target := rotation*(pivot-origin)+origin
	var best: float = pow(65.0*ax.mm,2)
	var pick := -1
	for j in candidates:
		var diff := points[j]+dirs[j]*moves[j]-target
		var cost := diff.length_squared()+3.0*pow(diff.dot(up),2)
		if inset>0.0:
			# A broad cuirass and a narrow back have different radii.
			var arc := (target-origin).slide(up).angle_to((target+diff-origin).slide(up))
			cost = pow(arc*180*ax.mm,2)+pow(diff.dot(up),2)
		if cost<best:
			pick=j
			best=cost
	if pick<0:return
	mount[1]=pick
	mount.append(Transform3D(rotation,points[pick]+dirs[pick]*moves[pick]-rotation*pivot))

# //#GPT: Rotate the tangent frame with the hardware, retaining handedness.
static func rotate_frame(a: Array, v: int, rot: Basis) -> void:
	if a[Mesh.ARRAY_NORMAL]!=null: a[Mesh.ARRAY_NORMAL][v]=(rot*a[Mesh.ARRAY_NORMAL][v]).normalized()
	if a[Mesh.ARRAY_TANGENT]==null: return
	var t: PackedFloat32Array = a[Mesh.ARRAY_TANGENT]
	var i := 4*v
	var q := (rot*Vector3(t[i],t[i+1],t[i+2])).normalized()
	for j in 3: a[Mesh.ARRAY_TANGENT][i+j]=q[j]
