extends RefCounted
## Convert the same slider values to two physical endpoints and interpolate in metres.
var start: Dictionary
var end: Dictionary
var amount := 0.0
var blend := 0.0
var scale := 1.0
var first: Array
var last: Array
var pose: Array[Vector3] = []
var weights: Dictionary = {}
var legs: float
var tracks: Dictionary = {}

# //#GPT: precompute the difference of the pelvis channels once. The squat uses two
# sets of IK rotations for the legs and the arms. Other takes share rotation curves.
func _init(config: Dictionary) -> void:
	start = config.start
	end = config
	for key in end.tracks:
		var g: Dictionary = start.tracks[key]
		var o: Dictionary = end.tracks[key]
		var diff: Array[float] = []
		for i in o.times.size():
			diff.append(g.pelvis[3*i+1] - o.pelvis[3*i+1])
		tracks[key] = {"diff":diff,"g":g,"o":o}

static func factors(profile: Dictionary, values: Dictionary) -> Array:
	var row: Dictionary = profile.curves[int(values.height - profile.min)]
	var z: Array = row.zero.duplicate()
	for i in row.steps.size():
		var v: float = values[profile.fields[i+1]]
		z[0] += v * row.steps[i][0]
		z[i+2] += v * row.steps[i][1]
		z[-1] += v * row.steps[i][2]
	return z

func point(base: Array, shifts: Array, z: Array, i: int) -> Vector3:
	var p := Vector3(base[i][0],base[i][1],base[i][2])
	for k in z.size():
		var d: Array = shifts[k][i]
		p += Vector3(d[0],d[1],d[2]) * float(z[k])
	return p

# //#GPT: compensate for different scale factors so a 210 cm goblin stays 210 cm.
func resize(values: Dictionary) -> void:
	amount = values.evolution * .01
	first = factors(start,values)
	last = factors(end,values)
	var from_scale := 1.0 / float(first.pop_front())
	var to_scale := 1.0 / float(last.pop_front())
	scale = lerpf(from_scale,to_scale,amount)
	blend = amount * to_scale / scale
	legs = lerpf(first.pop_back(),last.pop_back(),blend)
	pose.clear()
	for i in end.names.size():
		var a := point(end.goblinRest,start.shifts,first,i)
		var b := point(end.orcRest,end.shifts,last,i)
		pose.append(a.lerp(b,blend))

func add_shapes(base: Dictionary, profile: Dictionary, z: Array, prefix: String, strength: float) -> void:
	for k in base:
		weights[prefix+k] = base[k]*strength
	for i in z.size():
		weights[prefix+"size_"+profile.fields[i]] = z[i]*strength
	for k in profile.correctives:
		var pair: Array = profile.correctives[k]
		weights[prefix+k] = base.get(pair[0],0.0) * z[int(pair[1])] * strength

func shapes(base: Dictionary) -> Dictionary:
	weights = {"goblin":1.0-blend}
	add_shapes(base,start,first,"g_",1.0-blend)
	var final_build := base.duplicate()
	# The two body references are specific to the original pilot.
	if base.has("ref_muscular"):
		final_build.muscle = maxf(base.muscle,base.ref_muscular)
	if base.has("ref_young"):
		final_build.lean = maxf(base.lean,base.ref_young*(1.0-base.full))
	add_shapes(final_build,end,last,"",blend)
	return weights

func lift(clip: String, k: int, u: float) -> float:
	var track: Dictionary = tracks[clip]
	var a := lerpf(track.diff[k-1],track.diff[k],u)
	var b := 0.0
	for i in first.size():
		a += first[i]*lerpf(track.g.heights[k-1][i],track.g.heights[k][i],u)
		b += last[i]*lerpf(track.o.heights[k-1][i],track.o.heights[k][i],u)
	return lerpf(a,b,blend)

func rotation(q: Array, k: int) -> Quaternion:
	return Quaternion(q[4*k],q[4*k+1],q[4*k+2],q[4*k+3]).normalized()

# //#GPT: keep the current animation time. Blend both linked chains without resampling the rest of the pose.
func squat(sk: Skeleton3D, k: int, u: float) -> void:
	if blend >= 1.0:
		return
	for side in ["Left","Right"]:
		for part in ["UpLeg","Leg","Foot","Arm","ForeArm"]:
			var key: String = "mixamorig_"+side+part
			var q: Array = tracks.Squat.g.rotations[key]
			var id := sk.find_bone(key)
			var original := rotation(q,k-1).slerp(rotation(q,k),u)
			sk.set_bone_pose_rotation(id,original.slerp(sk.get_bone_pose_rotation(id),blend))

# //#GPT: slerping the two bent knees does not keep the intermediate ankles planted.
# Remove the millimetre-scale horizontal residual in each shin's local frame.
func plant(sk: Skeleton3D) -> void:
	for side in ["Left","Right"]:
		var id := sk.find_bone("mixamorig_"+side+"Foot")
		var error := sk.get_bone_global_rest(id).origin - sk.get_bone_global_pose(id).origin
		error.y = 0
		var shin := sk.get_bone_global_pose(sk.get_bone_parent(id))
		sk.set_bone_pose_position(id,sk.get_bone_pose_position(id)+shin.basis.inverse()*error)
