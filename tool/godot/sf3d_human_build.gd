extends RefCounted
## Human body presets for SF3D exports. Use one instance per visible body.
const TARGETS: Array[StringName] = [&"lean", &"athletic", &"muscle", &"full", &"strong", &"wiry", &"regular"]
var _mesh: MeshInstance3D
var _ids: Array[int] = []

# //#GPT: bind once, without relying on GLB node names or target order.
func _init(body: MeshInstance3D) -> void:
	for key in TARGETS:
		var index := body.find_blend_shape_by_name(key)
		if index < 0:
			push_error("Missing SF3D human shape " + key)
			return
		_ids.append(index)
	_mesh = body

# //#GPT: match the SF3D slider blend, including files exported with a non-neutral rest mesh.
func set_build(lean: float, full: float, muscle: float) -> void:
	if not is_instance_valid(_mesh):
		return
	lean = clampf(lean, 0.0, 1.0)
	full = clampf(full, 0.0, 1.0 - lean)
	muscle = clampf(muscle, 0.0, 1.0)
	var middle := 1.0 - full - lean
	_mesh.set_blend_shape_value(_ids[0], lean * (1.0 - muscle))
	_mesh.set_blend_shape_value(_ids[1], middle * (1.0 - absf(2.0 * muscle - 1.0)))
	_mesh.set_blend_shape_value(_ids[2], middle * maxf(0.0, 2.0 * muscle - 1.0))
	_mesh.set_blend_shape_value(_ids[3], full * (1.0 - muscle))
	_mesh.set_blend_shape_value(_ids[4], full * muscle)
	_mesh.set_blend_shape_value(_ids[5], lean * muscle)
	_mesh.set_blend_shape_value(_ids[6], middle * maxf(0.0, 1.0 - 2.0 * muscle))

