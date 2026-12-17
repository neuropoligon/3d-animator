extends Node
## Plays SF3D's sampled rigid transforms on independent left and right plates.
var clips: Dictionary
var paired: Dictionary
var chest: MeshInstance3D
var player: AnimationPlayer
var surfaces := []
var panels := []

# //#GPT: bind only the specific fitted item that supplied the contact samples.
static func attach(room, pl: AnimationPlayer, worn: Dictionary) -> void:
	_attach_track(room, pl, worn, "res://head_fit.json")
	_attach_track(room, pl, worn, "res://thigh_fit.json")


# //#GPT: Separate tracks let the chest and waist pieces be toggled independently.
static func _attach_track(room, pl: AnimationPlayer, worn: Dictionary, path: String) -> void:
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
		var side := 0 if bounds.get_center().x > 0 else 1
		if path == "res://thigh_fit.json":
			if not (mi.name.ends_with("_L") or mi.name.ends_with("_R")): continue
			side = 0 if mi.name.ends_with("_L") else 1
			driver.panels.append([mi,side])
		elif bounds.position.x < 0 and bounds.end.x > 0:
			continue
		for i in mi.mesh.get_surface_count():
			var mat := mi.get_surface_override_material(i) as ShaderMaterial
			if not mat or not mat.shader or not mat.shader.code.contains("void vertex() {"):
				continue
			var sh := Shader.new()
			sh.code = mat.shader.code.replace("void vertex() {", """
uniform vec3 sf_head_clearance;
uniform vec3 sf_cap_pivot;
uniform vec3 sf_cap_turn;
void vertex() {
	float angle = length(sf_cap_turn);
	if (angle > 0.00001) {
		mat3 tilt = mat3(vec3(1.,0.,0.),vec3(0.,1.,0.),vec3(0.,0.,1.));
		vec3 axis = sf_cap_turn / angle;
		mat3 skew = mat3(vec3(0.,axis.z,-axis.y),vec3(-axis.z,0.,axis.x),vec3(axis.y,-axis.x,0.));
		tilt += sin(angle)*skew + (1.-cos(angle))*skew*skew;
		VERTEX = sf_cap_pivot + tilt*(VERTEX-sf_cap_pivot);
		NORMAL = tilt*NORMAL;
		TANGENT = tilt*TANGENT;
		BINORMAL = tilt*BINORMAL;
	}
	VERTEX += sf_head_clearance;
""")
			mat.shader = sh
			driver.surfaces.append([mat,side])
	room.add_child(driver)

# //#GPT: timeline interpolation works for seeking, pausing and replay without accumulating motion.
func _process(_delta: float) -> void:
	var source := paired if is_instance_valid(chest) and chest.is_visible_in_tree() else clips
	# //#GPT: Seeking to the last key can stop playback while the final pose is held.
	var label := player.current_animation
	if label.is_empty() and not player.assigned_animation.is_empty() and player.current_animation_position>0.0:
		label=player.assigned_animation
	var clip = source.get(label)
	var offsets := [Vector3.ZERO,Vector3.ZERO]
	var pivots := [Vector3.ZERO,Vector3.ZERO]
	var turns := [Vector3.ZERO,Vector3.ZERO]
	if clip and not clip.offsets.is_empty():
		var f := clampf((player.current_animation_position-clip.start)*clip.fps,0,clip.offsets.size()-1)
		var a := floori(f)
		var b := mini(a+1,clip.offsets.size()-1)
		for side in 2:
			var u = clip.offsets[a][side]
			var v = clip.offsets[b][side]
			offsets[side] = Vector3(u[0],u[1],u[2]).lerp(Vector3(v[0],v[1],v[2]),f-a)
			# //#GPT: The application supplies the rotation vector and pivot. Older tracks only translate.
			if clip.has("hinges") and clip.hinges.size() == clip.offsets.size():
				var x = clip.hinges[a][side]
				var y = clip.hinges[b][side]
				pivots[side] = Vector3(x[0],x[1],x[2]).lerp(Vector3(y[0],y[1],y[2]),f-a)
				turns[side] = Vector3(x[3],x[4],x[5]).lerp(Vector3(y[3],y[4],y[5]),f-a)
	# //#GPT: Publish the sampled rigid transform to the lining in the same frame.
	var refresh := {}
	for panel in panels:
		var mi: MeshInstance3D = panel[0]
		if not is_instance_valid(mi): continue
		var side: int = panel[1]
		var turn: Vector3 = turns[side]
		var rot := Basis(turn.normalized(),turn.length()) if turn.length()>0.00001 else Basis.IDENTITY
		var pivot: Vector3 = pivots[side]
		mi.set_meta("sf3d_panel_pose",Transform3D(rot,pivot-rot*pivot+offsets[side]))
		for watcher in mi.get_meta("sf3d_panel_watch",[]):
			if is_instance_valid(watcher): refresh[watcher]=true
	for watcher in refresh: watcher.update_pose()
	for pair in surfaces:
		pair[0].set_shader_parameter("sf_head_clearance",offsets[pair[1]])
		pair[0].set_shader_parameter("sf_cap_turn",turns[pair[1]])
		pair[0].set_shader_parameter("sf_cap_pivot",pivots[pair[1]])
