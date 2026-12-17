extends "res://sf3d_qa_probe.gd"
## Freeze each sampled pose and switch only materials for the corresponding ID image.
var replacements := []
var palette := {}
var output: String
var frames := []
var bodies := {}
var skin_surfaces := []
var depth_materials := []
var scan_layers := {}
var cuts := []

# //#GPT: Orthographic camera at 1.6 heights. Pack item ID and 12-bit view depth into sRGB.
# The same vertex deformation and fragment discard are used in both passes.
# //#GPT: Within each ID bin distinguish real pouch vertices from leather and hardware.
# No extra pass or removal of the attachment from the visible outfit.
func depth_material(mat, item, strap := false):
	if not mat is ShaderMaterial or not mat.shader.code.contains("void fragment() {"):
		return flat(Color.MAGENTA)
	var copy = mat.duplicate()
	var shader := Shader.new()
	var code: String = mat.shader.code
	var pos := code.find("ALBEDO = vec3(", code.find("void fragment() {"))
	if pos < 0:
		return flat(Color.MAGENTA)
	var prefix := code.left(pos).replace("void vertex() {","varying float scan_z;\nvoid vertex() {")
	prefix = prefix.replace("POSITION = c;", "scan_z = -v.z;\nPOSITION = c;")
	if not prefix.contains("scan_z = -v.z;"):
		return flat(Color.MAGENTA)
	var marker := str(float(item*8 + (2 if strap else 0)))
	if code.contains("void swing_pouch("):
		prefix = prefix.replace("void vertex() {","varying float scan_mount;\nvoid vertex() {\n scan_mount = UV2.y;")
		marker = "(scan_mount > 1.5 ? " + str(float(item*8-2)) + " : " + marker + ")"
	shader.code = prefix + """
	float h = 2.0 / (abs(PROJECTION_MATRIX[1][1]) * 1.60);
	float q = floor(clamp((scan_z / h - 0.6) * 2048.0, 1.0, 4094.0));
	vec3 rgb = vec3(%s, floor(q/64.0)*4.0, mod(q,64.0)*4.0) / 255.0;
	ALBEDO = OUTPUT_IS_SRGB ? rgb : mix(rgb / 12.92, pow((rgb + 0.055) / 1.055, vec3(2.4)), greaterThan(rgb, vec3(0.04045)));
""" % marker + code.substr(code.find(";",pos)+1)
	copy.shader = shader
	return copy

# //#GPT: Record the visible skin depth before removing it to inspect a visor opening.
func skin_material(source):
	var mat := ShaderMaterial.new()
	var cull := "cull_back"
	if source is BaseMaterial3D:
		if source.cull_mode == BaseMaterial3D.CULL_DISABLED: cull = "cull_disabled"
		if source.cull_mode == BaseMaterial3D.CULL_FRONT: cull = "cull_front"
	var shader := Shader.new()
	shader.code = """shader_type spatial;
render_mode unshaded, %s;
void fragment() {
	float h = 2.0 / (abs(PROJECTION_MATRIX[1][1]) * 1.60);
	float q = floor(clamp((-VERTEX.z / h - 0.6) * 2048.0, 1.0, 4094.0));
	vec3 rgb = vec3(64.0, floor(q/64.0)*4.0, mod(q,64.0)*4.0) / 255.0;
	ALBEDO = OUTPUT_IS_SRGB ? rgb : mix(rgb / 12.92, pow((rgb + 0.055) / 1.055, vec3(2.4)), greaterThan(rgb, vec3(0.04045)));
}""" % cull
	mat.shader = shader
	return mat

# //#GPT: Hide lower layers from the camera only. Do not trigger refitting or change pose.
func capture_depth():
	for entry in skin_surfaces:
		entry[0].set_surface_override_material(entry[1], entry[2])
	for pair in depth_materials:
		var entry = pair[0]
		var mat = pair[1]
		if mat is ShaderMaterial:
			for param in entry[4].shader.get_shader_uniform_list():
				mat.set_shader_parameter(param.name,entry[4].get_shader_parameter(param.name))
		entry[0].set_surface_override_material(entry[1],mat)
	await RenderingServer.frame_post_draw
	if root.get_texture().get_image().save_png(output.path_join("%03d_front.png" % frames.size())) != OK:
		return FAILED
	for mi in bodies:
		mi.layers = 0
	await RenderingServer.frame_post_draw
	var result = root.get_texture().get_image().save_png(output.path_join("%03d_depth.png" % frames.size()))
	for cut in cuts:
		if result != OK: break
		for mi in scan_layers:
			if scan_layers[mi][1] < cut:
				mi.layers = 0
		await RenderingServer.frame_post_draw
		var file := "%03d_cut%d.png" % [frames.size(), cuts.find(cut)]
		result = root.get_texture().get_image().save_png(output.path_join(file))
	for mi in scan_layers:
		mi.layers = scan_layers[mi][0]
	for mi in bodies:
		mi.layers = bodies[mi]
	return result

# //#GPT: Retain the actual shader instances updated by shoulder and joint callbacks.
# //#GPT: Use original material slots for the depth pass, not the replacement shader.
func register_surface(mi: MeshInstance3D, color: Color, item := 0):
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
		var entry = [mi,i,whole,before[i][0],id_mat]
		replacements.append(entry)
		if item:
			var material := mi.mesh.surface_get_material(i)
			var strap := material != null and material.resource_name.to_lower().get_slice(".", 0).ends_with("_strap")
			depth_materials.append([entry,depth_material(id_mat,item,strap)])
		else:
			bodies[mi] = mi.layers
			if id_mat is BaseMaterial3D and id_mat.albedo_color == Color.CYAN:
				skin_surfaces.append([mi, i, skin_material(id_mat)])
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
	for key in ["cast","jump","slash","aim","crouch","sit","seated","pickup","walk","block","idle",""]:
		for label in names:
			if (key == "" or key in label.to_lower()) and not label in chosen:
				chosen.append(label)
				if chosen.size() == 8:
					return chosen
				if key != "":
					break
	return chosen

# //#GPT: Use 3 channel levels. Reserve black for the background, blue for lining and cyan for skin.
# //#GPT: Collect optional posed triangles with the same cameras and animation samples.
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
		# //#GPT: Record the resolved belt level here, while this outfit is actually visible.
		var level := float(shown[0].get_meta("sf3d_layer",0))
		palette[str(index)] = {"item":key,"layer":level}
		if shown[0].get_meta("sf3d_kind", "") == "belt":
			palette[str(index)]["belt"] = true
		if shown[0].has_meta("sf3d_belt_layers") and level > float(room.Equip.LAYER["belt"]):
			palette[str(index)]["autoBelt"] = true
		for mi in shown:
			scan_layers[mi] = [mi.layers, level]
			register_surface(mi,col,index)
	# Bound extra captures on outfits with many custom levels. Cuts must stay ascending.
	var levels_used := []
	for info in palette.values():
		if not levels_used.has(info.layer): levels_used.append(info.layer)
	levels_used.sort()
	for threshold in [2.0, 3.0, 3.2, 4.0, 5.0]:
		for level in levels_used:
			if level >= threshold:
				if level > levels_used[0] and not cuts.has(level): cuts.append(level)
				break
	# //#GPT: Capture the belt itself even at its default 2.9 level over a mail shirt.
	for info in palette.values():
		if info.get("belt", false) and info.layer > levels_used[0] and not cuts.has(info.layer):
			cuts.append(info.layer)
	cuts.sort()
	# //#GPT: Optional posed mesh readback shares a pose across the three camera angles.
	var tri = null
	if "--triangles" in OS.get_cmdline_user_args():
		tri=load("res://sf3d_tri_capture.gd").new()
		var stream := FileAccess.open(output.path_join("faces.bin"),FileAccess.WRITE)
		for mi in bodies:
			if mi.is_visible_in_tree() and mi.skin: tri.add(mi,8,stream)
		for mi in scan_layers:
			for key in palette:
				if mi in room._worn[palette[key].item]: tri.add(mi,int(key),stream)
		stream.close()
		room._cam.cull_mask &= ~tri.MASK
		if not tri.supported or tri.total==0 or tri.total>root.size.x*root.size.y:
			push_warning("Triangle capture unavailable, keeping projection scan")
			tri=null
	room._cam.projection = Camera3D.PROJECTION_ORTHOGONAL
	room._cam.size = room._h * 1.60
	room._dist = room._h * 1.6
	room._pitch = 0.04
	for label in samples(player):
		player.play(label,0.0)
		var last := maxi(0,ceili(player.get_animation(label).length*30)-1)
		var seen := {}
		var checks := [roundi(last*.25),roundi(last*.5),roundi(last*.75)]
		var focus := {"GreatJumpAttack":17,"GreatCast":73,"SitIdle":29,"SeatedIdle":29,"Pickup":25}
		if focus.has(label): checks.append(mini(last,focus[label]))
		for f in checks:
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
				if tri: tri.camera(room._cam,room._target,room._h)
				for ids in [false,true]:
					switch_ids(ids)
					await RenderingServer.frame_post_draw
					var name := ("%03d_id.png" if ids else "%03d.png") % frames.size()
					if root.get_texture().get_image().save_png(output.path_join(name)) != OK:
						quit(5)
						return
				if await capture_depth() != OK:
					quit(5)
					return
				frames.append({"clip":label,"frame":f,"yaw":angle})
			switch_ids(false)
			if tri and not await tri.save(room,root,output,frames.size()-3):
				quit(6)
				return
			room.process_mode = Node.PROCESS_MODE_INHERIT
	if tri: tri.finish(output)
	var log_file := FileAccess.open(output.path_join("scan.json"),FileAccess.WRITE)
	log_file.store_string(JSON.stringify({"palette":palette,"frames":frames,"depth":1,"cuts":cuts,"skinDepth":true}))
	log_file.close()
	print("LAYER_SCAN_OK ",frames.size())
	quit(0 if not frames.is_empty() else 2)
