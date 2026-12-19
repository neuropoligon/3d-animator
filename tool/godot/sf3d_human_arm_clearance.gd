extends SkeletonModifier3D
## SF3D HM08 A-pose, Godot 4.7.2. Use on the uncorrected male_motion.glb.
## Do not add a second correction to the baked GLBs in animated/.
@export var body: MeshInstance3D
var proportions: Dictionary = {}
const PARTS: Array[String] = ["clavicle", "shoulder01", "upperarm01", "upperarm02",
		"lowerarm01", "lowerarm02", "wrist"]
const NAMES: Array[StringName] = [&"lean", &"athletic", &"muscle", &"full", &"strong", &"wiry", &"regular"]
const PROFILES: Array[Vector2] = [Vector2.ZERO, Vector2(.008, 6), Vector2(.015, 7),
		Vector2(.028, 11), Vector2(.024, 10), Vector2(.002, 3), Vector2(.003, 4)]
var _ids: Array[int] = []
var _arms: Array[PackedInt32Array] = []
var _chest: Quaternion

# //#GPT: bind once to the human chain including both twist segments.
func _ready() -> void:
	var sk := get_skeleton()
	if not sk or not body:
		push_error("Human arm clearance needs the displayed skeleton and body.")
		return
	for shape in NAMES:
		var index := body.find_blend_shape_by_name(shape)
		if index < 0:
			push_error("Missing human blend shape " + shape)
			return
		_ids.append(index)
	var spine := sk.find_bone("spine01")
	if spine < 0:
		push_error("Missing spine01")
		return
	_chest = sk.get_bone_global_rest(spine).basis.get_rotation_quaternion()
	for side: String in [".L", ".R"]:
		var chain := PackedInt32Array()
		var parent := spine
		for part in PARTS:
			var i := sk.find_bone(part + side)
			if i < 0 or sk.get_bone_parent(i) != parent:
				push_error("Incompatible human arm " + part + side)
				return
			chain.append(i)
			parent = i
		_arms.append(chain)

# //#GPT: use the morph values on the displayed mesh, including partially blended builds.
func _process_modification_with_delta(_delta: float) -> void:
	if _arms.size() != 2 or not is_instance_valid(body):
		return
	var profile := Vector2.ZERO
	var total := 0.0
	for i in _ids.size():
		var amount := body.get_blend_shape_value(_ids[i])
		total += amount
		profile += PROFILES[i] * amount
	profile += PROFILES[-1] * (1.0 - total)
	# //#GPT: match the short-arm and narrow-shoulder allowance in the constructor.
	if not proportions.is_empty():
		var short := maxf(0, 175.0 - proportions.height) / 35.0
		var extra := maxf(0, .00155 * maxf(proportions.chest, proportions.pelvis) - .00188 * proportions.shoulders)
		var bulk := body.get_blend_shape_value(_ids[3]) + body.get_blend_shape_value(_ids[4])
		profile.x += short * (.006 + .012 * bulk) + extra * .58
		profile.y += short * 2.8 + extra * 132 + .065 * maxf(0, proportions.hands) + .075 * maxf(0, -proportions.arms)
	_apply_arm(get_skeleton(), _arms[0], 1.0, profile)
	_apply_arm(get_skeleton(), _arms[1], -1.0, profile)

# //#GPT: match the SF3D solver in neutral chest coordinates after the animation mixer.
func _apply_arm(sk: Skeleton3D, ids: PackedInt32Array, side: float, profile: Vector2) -> void:
	var frame := _chest * sk.get_bone_pose_rotation(ids[0]) * sk.get_bone_pose_rotation(ids[1])
	var upper := sk.get_bone_pose_rotation(ids[2])
	var twist := sk.get_bone_pose_rotation(ids[3])
	var distal := frame * upper * twist
	var lower := sk.get_bone_pose_rotation(ids[4])
	var reach := sk.get_bone_pose_position(ids[3]) + twist * sk.get_bone_pose_position(ids[4])
	reach = frame * (upper * reach.normalized())
	var wrist := sk.get_bone_pose_position(ids[5]) + sk.get_bone_pose_rotation(ids[5]) * sk.get_bone_pose_position(ids[6])
	wrist = distal * (lower * wrist.normalized())
	var near_side := smoothstep(.05, .79, -reach.y) * (1.0 - .8 * smoothstep(.42, .8, side * reach.x))
	var flex := 1.0 - smoothstep(.58, .98, reach.dot(wrist))
	var extra := 5.0 * flex * (1.0 - smoothstep(.014, .028, profile.x))
	var angle := deg_to_rad(side * (profile.y + extra) * near_side)
	var bend := -.84 * angle * smoothstep(.46, .94, -wrist.y)
	var delta := frame.inverse() * Vector3(side * profile.x * near_side, 0, 0)
	sk.set_bone_pose_position(ids[2], sk.get_bone_pose_position(ids[2]) + delta)
	sk.set_bone_pose_rotation(ids[2], Quaternion(frame.inverse() * Vector3.BACK, angle) * upper)
	sk.set_bone_pose_rotation(ids[4], Quaternion(distal.inverse() * Vector3.BACK, bend) * lower)

