extends SkeletonModifier3D
## SF3D evolved orc, Godot 4.7.2. Attach directly to the displayed Skeleton3D.
## Reads per-instance blend shapes after animation. No per-clip tracks or saved poses.
## Source of the coefficients: tool/web/front/src/components/useMotionPreview.ts

@export var body: MeshInstance3D
var proportions: Dictionary = {}
var goblin := false
var gear_margin := 0.0
const SHAPES: Array[StringName] = [&"lean", &"full", &"muscle"]
const PREFIX := "mixamorig_"
const REFERENCE_UPPER_ARM := 0.136286

class Arm:
	var shoulder: int
	var upper: int
	var lower: int
	var side: float
	var shift: Vector3

var _arms: Array[Arm] = []
var _lean: int
var _full: int
var _muscle: int

# //#GPT: bind once per actor and ignore meshes with only the dental lean target.
func _ready() -> void:
	var sk := get_skeleton()
	if sk == null:
		push_error("Orc arm clearance requires a Skeleton3D parent.")
		return
	if not body:
		for child in sk.get_children():
			var candidate := child as MeshInstance3D
			if candidate and _has_shapes(candidate):
				body = candidate
				break
	if not body or not _has_shapes(body):
		push_error("Orc arm clearance requires the body mesh with lean, full and muscle.")
		return
	_lean = body.find_blend_shape_by_name(&"lean")
	_full = body.find_blend_shape_by_name(&"full")
	_muscle = body.find_blend_shape_by_name(&"muscle")
	for label: String in ["Left", "Right"]:
		var arm := Arm.new()
		arm.side = 1.0 if label == "Left" else -1.0
		arm.shoulder = sk.find_bone(PREFIX + label + "Shoulder")
		arm.upper = sk.find_bone(PREFIX + label + "Arm")
		arm.lower = sk.find_bone(PREFIX + label + "ForeArm")
		if (mini(arm.shoulder, mini(arm.upper, arm.lower)) < 0
				or sk.get_bone_parent(arm.upper) != arm.shoulder
				or sk.get_bone_parent(arm.lower) != arm.upper):
			_arms.clear()
			push_error("Incompatible SF3D arm chain: " + label)
			return
		var unit_scale := sk.get_bone_rest(arm.lower).origin.length() / REFERENCE_UPPER_ARM
		if goblin:
			unit_scale = 1.0
		var lateral := Vector3(0.24 * arm.side, 0.97, -0.055 * arm.side)
		var up := Vector3(0.97 * arm.side, -0.24, 0.014 * arm.side)
		arm.shift = (lateral * 0.055 + up * 0.013) * unit_scale
		_arms.append(arm)

# //#GPT: the body can be assigned explicitly if the scene also has morphing equipment.
func _has_shapes(mesh: MeshInstance3D) -> bool:
	if not mesh.mesh:
		return false
	for shape in SHAPES:
		if mesh.find_blend_shape_by_name(shape) < 0:
			return false
	return true

# //#GPT: Godot restores the animation pose and handles modifier influence each frame.
func _process_modification_with_delta(_delta: float) -> void:
	if _arms.is_empty() or not is_instance_valid(body):
		return
	var full := clampf(body.get_blend_shape_value(_full), 0.0, 1.0)
	var muscle := clampf(body.get_blend_shape_value(_muscle), 0.0, 1.0)
	var base := 1.0 - clampf(body.get_blend_shape_value(_lean), 0.0, 1.0)
	# //#GPT: apply the same after-pose clearance to the original pilot and evolved proportions.
	var ref := body.find_blend_shape_by_name(&"ref_muscular")
	if ref >= 0:
		muscle += body.get_blend_shape_value(ref)
	# //#GPT: geometry morphs are split between endpoints. Use the actual build once.
	var fraction := 0.0 if goblin else 1.0
	if proportions.has("evolution"):
		fraction = proportions.evolution * .01
		full = proportions.full * .01
		muscle = proportions.muscle * .01
		base = 1.0 - proportions.lean * .01
	var bulk := (full + 0.31 * muscle) * lerpf(.78,1.0,fraction)
	base *= lerpf(.8,1.0,fraction)
	var extra := 0.0
	var short := 0.0
	var reserve := 0.0
	if not proportions.is_empty():
		var p := proportions
		extra = maxf(0, maxf(p.pelvis, p.chest) * .0013 - p.shoulders * lerpf(.00097,.00156,fraction))
		short = maxf(0, -p.arms) * .09 + maxf(0, p.hands) * .05
		reserve = extra * .54 * bulk + .008 * maxf(0, 100 - p.height) / 35.0 * full
	# //#GPT: allow for the thickness of the active bracers and cuirass.
	extra += gear_margin
	var sk := get_skeleton()
	for arm in _arms:
		var upper := sk.get_bone_pose_rotation(arm.upper)
		var lower := sk.get_bone_pose_rotation(arm.lower)
		var clavicle := sk.get_bone_pose_rotation(arm.shoulder)
		var forward := smoothstep(0.12, 0.4, -(upper * Vector3.UP).z)
		var alignment := (lower * Vector3.UP).y
		var flex := 1.0 - smoothstep(0.30, 0.82, alignment)
		var direction := clavicle * (upper * sk.get_bone_pose_position(arm.lower).normalized())
		var down := -direction.y
		var outward := -arm.side * direction.x
		var wide := smoothstep(0.42, 0.88, outward)
		var rear := smoothstep(0.05, 0.69, direction.z)
		var opened := smoothstep(0.25, 0.63, outward) * smoothstep(-0.26, 0.18, alignment)
		var along := smoothstep(-0.20, 0.65, down) * (1.0 - 0.38 * wide) * (1.0 - 0.44 * opened * flex)
		var reach := smoothstep(-0.50, 0.32, down) * (1.0 - smoothstep(0.68, 0.98, outward))
		var spread := along * (short + extra * 85 + 7.0 * base + (19.0 - 14.0 * forward) * bulk
				+ flex * (7.0 * base + (10.0 - 20.0 * rear) * bulk))
		var bend := along * (1.0 - 0.65 * flex) * (3.0 * base
				+ (31.0 - 15.0 * forward) * bulk - 2.0 * full * muscle)
		var offset := arm.shift * (reach * (bulk + 0.17 * muscle * (1.0 - full) + extra / .055)
				+ reserve / .055 * smoothstep(-.65, .18, down))
		sk.set_bone_pose_position(arm.upper, sk.get_bone_pose_position(arm.upper) + offset)
		# Three.js positive local Z corresponds to Vector3.BACK in Godot.
		sk.set_bone_pose_rotation(arm.upper, Quaternion(Vector3.BACK, deg_to_rad(-arm.side * spread)) * upper)
		sk.set_bone_pose_rotation(arm.lower, Quaternion(Vector3.BACK, deg_to_rad(arm.side * bend)) * lower)

