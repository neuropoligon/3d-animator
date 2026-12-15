extends "res://sf3d_qa_probe.gd"
## Freeze each sampled pose and switch only materials for the corresponding ID image.
var replacements := []
var palette := {}
var output: String
var frames := []

# //#GPT: Retain the actual shader instances updated by shoulder and joint callbacks.
func register_surface(mi: MeshInstance3D, color: Color):
	if not mi.mesh:
		return
	var before := []
	var whole = mi.material_override
	for i in mi.mesh.get_surface_count():
		before.append([mi.get_surface_override_material(i),mi.get_active_material(i)])
	mark(mi,color)
	for i in before.size():
		var id_mat = mi.get_surface_override_material(i)
		var src = before[i][1]
		if src is ShaderMaterial and id_mat is ShaderMaterial:
			# A private copy prevents two items with shared materials from sharing an ID.
			id_mat.set_meta("scan_source",src)
		replacements.append([mi,i,whole,before[i][0],id_mat])
		mi.set_surface_override_material(i,before[i][0])
	mi.material_override = whole

# //#GPT: Copy live deformation uniforms after evaluating the pose, before drawing its mask.
func switch_ids(on: bool):
	for entry in replacements:
		var mi = entry[0]
		var mat = entry[4]
		if on and mat.has_meta("scan_source"):
			var src = mat.get_meta("scan_source")
			for param in src.shader.get_shader_uniform_list():
				mat.set_shader_parameter(param.name,src.get_shader_parameter(param.name))
		mi.material_override = null if on else entry[2]
		mi.set_surface_override_material(entry[1],mat if on else entry[3])

# //#GPT: Include raised arms, turns and crouches, with a fallback for custom clip names.
func samples(player):
	var names := []
	for label in player.get_animation_list():
		if label != "RESET" and player.get_animation(label).length > 0:
			names.append(label)
	var chosen := []
	for key in ["cast","jump","slash","aim","crouch","sit","walk","block","idle",""]:
		for label in names:
			if (key == "" or key in label.to_lower()) and not label in chosen:
				chosen.append(label)
				if chosen.size() == 8:
					return chosen
				if key != "":
					break
	return chosen

# //#GPT: Use 3 channel levels. Reserve black for the background, blue for lining and cyan for skin.
func run():
	output = OS.get_cmdline_user_args()[0]
	var room = load("res://wardrobe.tscn").instantiate()
	root.add_child(room)
	await process_frame
	await process_frame
	var player: AnimationPlayer = room._player
	if not player:
		quit(2)
		return
	player.callback_mode_process = AnimationMixer.ANIMATION_CALLBACK_MODE_PROCESS_MANUAL
	var sk = room.Equip.skeleton_of(room._model)
	for n in room.get_children():
		if n is CanvasLayer or (n is MeshInstance3D and n.mesh is PlaneMesh):
			n.visible = false
	for env in room.find_children("*","WorldEnvironment",true,false):
		env.environment.background_mode = Environment.BG_COLOR
		env.environment.background_color = Color.BLACK
	for mi in room._model.find_children("*","MeshInstance3D",true,false):
		if not mi.has_meta("sf3d_piece"):
			register_surface(mi, Color.CYAN)
	var index := 0
	var levels := [0.0,0.21586,1.0]
	for key in room._worn:
		var shown = room._worn[key].filter(func(mi): return mi.is_visible_in_tree())
		if shown.is_empty():
			continue
		index += 1
		while index in [2,8]:
			index += 1
		if index > 26:
			quit(3)
			return
		var col := Color(levels[index/9],levels[(index/3)%3],levels[index%3])
		palette[str(index)] = {"item":key,"layer":shown[0].get_meta("sf3d_layer",0)}
		for mi in shown:
			register_surface(mi,col)
	room._cam.projection = Camera3D.PROJECTION_ORTHOGONAL
	room._cam.size = room._h * 1.28
	room._dist = room._h * 1.6
	room._pitch = 0.04
	for label in samples(player):
		player.play(label,0.0)
		var last := maxi(0,ceili(player.get_animation(label).length*30)-1)
		var seen := {}
		for f in [roundi(last*.25),roundi(last*.5),roundi(last*.75)]:
			if seen.has(f):
				continue
			seen[f] = true
			player.seek(f/30.0,true)
			sk.force_update_all_bone_transforms()
			await process_frame
			await process_frame
			room._target = room._bone_world(sk,"Hips")
			if not room._target.is_finite():
				quit(4)
				return
			room.process_mode = Node.PROCESS_MODE_DISABLED
			for angle in [0,55,180]:
				room._yaw = deg_to_rad(angle)
				room._place_camera()
				for ids in [false,true]:
					switch_ids(ids)
					await RenderingServer.frame_post_draw
					var name := ("%03d_id.png" if ids else "%03d.png") % frames.size()
					if root.get_texture().get_image().save_png(output.path_join(name)) != OK:
						quit(5)
						return
				frames.append({"clip":label,"frame":f,"yaw":angle})
			switch_ids(false)
			room.process_mode = Node.PROCESS_MODE_INHERIT
	var log_file := FileAccess.open(output.path_join("scan.json"),FileAccess.WRITE)
	log_file.store_string(JSON.stringify({"palette":palette,"frames":frames}))
	log_file.close()
	print("LAYER_SCAN_OK ",frames.size())
	quit(0 if not frames.is_empty() else 2)
