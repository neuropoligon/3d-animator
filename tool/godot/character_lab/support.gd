extends SkeletonModifier3D
## Corrections are evaluated after the animation mixer, including paused and scrubbed poses.
var evolution
var player: AnimationPlayer
var tracks: Dictionary
var clip := ""
var factors: Array
var root_id: int
var root_z: float
var leg_ratio: float

# //#GPT: preserve the recorded flight phase and planted-foot depth on the resized rig.
func _process_modification_with_delta(_delta: float) -> void:
	if not tracks.has(clip) or factors.is_empty() or player.assigned_animation != clip:
		return
	var track: Dictionary = tracks[clip]
	var t := player.current_animation_position
	var times: Array = track.times
	var k := clampi(times.bsearch(t), 1, times.size() - 1)
	var u := clampf(inverse_lerp(times[k-1], times[k], t), 0.0, 1.0)
	var pos := get_skeleton().get_bone_pose_position(root_id)
	if evolution:
		pos.y += evolution.lift(clip,k,u)
		if clip == "Squat":
			evolution.squat(get_skeleton(),k,u)
	else:
		for i in factors.size():
			pos.y += factors[i] * lerpf(track.heights[k-1][i], track.heights[k][i], u)
	if clip == "Squat":
		pos.z += (pos.z - root_z) * leg_ratio
	get_skeleton().set_bone_pose_position(root_id, pos)
	if evolution and clip == "Squat":
		evolution.plant(get_skeleton())
