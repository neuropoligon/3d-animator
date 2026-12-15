extends Node
## Plays SF3D's sampled translations on independent left and right shoulder shells.
var clips: Dictionary
var paired: Dictionary
var chest: MeshInstance3D
var player: AnimationPlayer
var surfaces := []

# //#GPT: bind only the specific fitted item that supplied the contact samples.
static func attach(room, pl: AnimationPlayer, worn: Dictionary) -> void:
	var path := "res://head_fit.json"
	if not FileAccess.file_exists(path):
		return
	var data = JSON.parse_string(FileAccess.get_file_as_string(path))
	if not data is Dictionary or not worn.has(data.get("item","")):
		return
	var driver := new()
	driver.player = pl
	driver.clips = data.clips
	# //#GPT: Switch to the matching SF3D samples only while the chest is worn.
	var layer: Dictionary = data.get("layer", {})
	var pieces = worn.get(layer.get("item",""), [])
	if not pieces.is_empty():
		driver.chest = pieces[0]
		driver.paired = layer.clips
	for mi in worn[data.item]:
		if not mi.mesh:
			continue
		var bounds: AABB = mi.mesh.get_aabb()
		if bounds.position.x < 0 and bounds.end.x > 0:
			continue
		var side := 0 if bounds.get_center().x > 0 else 1
		for i in mi.mesh.get_surface_count():
			var mat := mi.get_surface_override_material(i) as ShaderMaterial
			if not mat or not mat.shader or not mat.shader.code.contains("void vertex() {"):
				continue
			var sh := Shader.new()
			sh.code = mat.shader.code.replace("void vertex() {", """
uniform vec3 sf_head_clearance;
void vertex() {
	VERTEX += sf_head_clearance;
""")
			mat.shader = sh
			driver.surfaces.append([mat,side])
	room.add_child(driver)

# //#GPT: timeline interpolation works for seeking, pausing and replay without accumulating motion.
func _process(_delta: float) -> void:
	var source := paired if is_instance_valid(chest) and chest.is_visible_in_tree() else clips
	var clip = source.get(player.current_animation)
	var offsets := [Vector3.ZERO,Vector3.ZERO]
	if clip and not clip.offsets.is_empty():
		var f := clampf((player.current_animation_position-clip.start)*clip.fps,0,clip.offsets.size()-1)
		var a := floori(f)
		var b := mini(a+1,clip.offsets.size()-1)
		for side in 2:
			var u = clip.offsets[a][side]
			var v = clip.offsets[b][side]
			offsets[side] = Vector3(u[0],u[1],u[2]).lerp(Vector3(v[0],v[1],v[2]),f-a)
	for pair in surfaces:
		pair[0].set_shader_parameter("sf_head_clearance",offsets[pair[1]])
