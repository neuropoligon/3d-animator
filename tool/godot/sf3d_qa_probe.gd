extends SceneTree
# One flat ID frame of the fitting room for the outfit QA: body cyan, pieces red (one green), background magenta.
# godot --path <wardrobe project> --resolution 1000x800 --audio-driver Dummy --script res://sf3d_qa_probe.gd -- \
#       <out.png> <clip> <frame> <yaw deg> <dist ratio> [outer item]
func _initialize():
	call_deferred("run")

func flat(c: Color) -> StandardMaterial3D:
	var m := StandardMaterial3D.new()
	m.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	m.albedo_color = c
	return m

# //#GPT: Optional --contrast uses one colour per layer, including separate
# bracer straps. Leave the regular numeric ID pass unchanged.
func contrast_colour(mi: MeshInstance3D, s: int) -> Color:
	if mi.mesh.surface_get_name(s)=="SF3D_Lining": return Color.BLUE
	if not mi.has_meta("sf3d_piece"): return Color.MAGENTA
	var mat := mi.mesh.surface_get_material(s)
	var suffix := mat.resource_name.to_lower().get_slice(".",0) if mat else ""
	match mi.get_meta("sf3d_kind",""):
		"undercloth","tunic","vest": return Color.GREEN
		"hauberk": return Color.CYAN
		"coif","pelerine": return Color(1,.35,0)
		"pauldron","rerebrace": return Color.WHITE
		"bracer":
			if suffix.ends_with("_strap"): return Color.RED
			if suffix.ends_with("_detail"): return Color(1,.6,.6)
			return Color(.04,.12,.52)
		"belt": return Color.YELLOW
		"trousers": return Color(.32,.08,.56)
		_: return Color(.18,.18,.18)

# //#GPT: preserve the SF3D vertex shader and alpha discard when identifying a moving layer.
func mark(mi: MeshInstance3D, color: Color):
	if not mi.mesh:
		return
	var whole = mi.material_override
	mi.material_override = null
	for s in mi.mesh.get_surface_count():
		var mat = whole if whole else mi.get_active_material(s)
		var c := Color.BLUE if mi.mesh.surface_get_name(s) == "SF3D_Lining" else color
		if "--contrast" in OS.get_cmdline_user_args(): c=contrast_colour(mi,s)
		var id_mat: Material = flat(c)
		if mat is ShaderMaterial and mat.shader and mat.shader.code.contains("ALBEDO = a.rgb;"):
			var sh := Shader.new()
			sh.code = mat.shader.code.replace("render_mode ", "render_mode unshaded, ").replace(
				"ALBEDO = a.rgb;", "ALBEDO = vec3(%f,%f,%f);" % [c.r,c.g,c.b])
			id_mat = mat.duplicate()
			id_mat.shader = sh
		elif mat is BaseMaterial3D:
			id_mat.cull_mode = mat.cull_mode
		mi.set_surface_override_material(s, id_mat)

# //#GPT: freeze a single evaluated pose for both captures and reject missing inputs.
func run():
	var a := OS.get_cmdline_user_args()
	var contrast := "--contrast" in a
	if contrast: a.remove_at(a.find("--contrast"))
	var out: String = a[0]
	var label: String = a[1]
	var frame := int(a[2])
	var yaw := float(a[3])
	var ratio := float(a[4])
	var outer: String = a[5] if a.size() > 5 else ""
	var inner: String = a[6] if a.size() > 6 else ""
	var joint: String = a[7] if a.size() > 7 else "Spine1"
	var normal: String = a[8] if a.size() > 8 else ""
	var room = load("res://wardrobe.tscn").instantiate()
	root.add_child(room)
	for ui in room.get_children():
		if ui is CanvasLayer:
			ui.visible = false
	await process_frame
	await process_frame
	var sk: Skeleton3D = room.Equip.skeleton_of(room._model)
	var player: AnimationPlayer = room._player
	player.callback_mode_process = AnimationMixer.ANIMATION_CALLBACK_MODE_PROCESS_MANUAL
	var clip := ""
	for c in player.get_animation_list():
		if str(c).get_file() == label:
			clip = c
			break
	if clip == "" or frame < 0 or frame / 30.0 > player.get_animation(clip).length + 0.00001:
		printerr("QA_INVALID_FRAME ", label, " ", frame)
		quit(1)
		return
	for item in [outer, inner]:
		if item != "" and (not room._worn.has(item) or room._worn[item].is_empty()):
			printerr("QA_UNKNOWN_ITEM ", item)
			quit(1)
			return
	player.play(clip, 0.0)
	player.seek(frame / 30.0, true)
	sk.force_update_all_bone_transforms()
	await process_frame
	await process_frame
	var target: Vector3 = room._bone_world(sk, joint)
	if not target.is_finite():
		printerr("QA_UNKNOWN_JOINT ", joint)
		quit(1)
		return
	room._target = target
	room._dist = room._h * ratio
	room._pitch = 0.04
	room._yaw = deg_to_rad(yaw)
	room._place_camera()
	room.process_mode = Node.PROCESS_MODE_DISABLED
	await RenderingServer.frame_post_draw
	await RenderingServer.frame_post_draw
	if normal != "" and root.get_texture().get_image().save_png(normal) != OK:
		quit(1)
		return
	var background := Color.BLACK if contrast else Color.MAGENTA
	var envs = room.find_children("*", "WorldEnvironment", true, false)
	if envs.size() > 0:
		envs[0].environment.background_mode = Environment.BG_COLOR
		envs[0].environment.background_color = background
	for n in room.get_children():
		if n is MeshInstance3D and n.mesh is PlaneMesh:
			n.material_override = flat(background)
	for n in room._model.find_children("*", "MeshInstance3D", true, false):
		var mi := n as MeshInstance3D
		if not mi.has_meta("sf3d_piece"):
			mark(mi, Color.CYAN)
	for key in room._worn:
		for mi in room._worn[key]:
			mark(mi, Color.GREEN if String(key) == outer else (Color.YELLOW if String(key) == inner else Color.RED))
	await RenderingServer.frame_post_draw
	await RenderingServer.frame_post_draw
	var err := root.get_texture().get_image().save_png(out)
	if err != OK:
		quit(1)
		return
	print("QA_PROBE ", out)
	quit()
