extends "res://sf3d_qa_probe.gd"
## Run in a generated wardrobe: -- <empty output directory> --lining --novolume

# //#GPT: retain the live material references used by skeleton_updated callbacks.
func paint(mi: MeshInstance3D, color: Color):
	if not mi.mesh:
		return
	var before := []
	for i in mi.mesh.get_surface_count():
		before.append(mi.get_active_material(i))
	mark(mi, color)
	for i in before.size():
		var id_mat = mi.get_active_material(i)
		if before[i] is ShaderMaterial and id_mat is ShaderMaterial:
			before[i].shader = id_mat.shader
			mi.set_surface_override_material(i, before[i])

# //#GPT: use the same wardrobe for all poses and keep distinct IDs for the four fitted pieces.
func run():
	var dest := OS.get_cmdline_user_args()[0]
	var replay := OS.get_cmdline_user_args().has("--views")
	var picks := {}
	if replay:
		var list = JSON.parse_string(FileAccess.get_file_as_string(dest.path_join("picks.json")))
		if not list is Array or list.is_empty():
			quit(5)
			return
		for i in list:
			picks[int(i)] = true
	var log_file := FileAccess.open(dest.path_join("views.jsonl" if replay else "frames.jsonl"), FileAccess.WRITE)
	if not log_file:
		quit(1)
		return
	var room = load("res://wardrobe.tscn").instantiate()
	root.add_child(room)
	await process_frame
	await process_frame
	var sk: Skeleton3D = room.Equip.skeleton_of(room._model)
	var pl: AnimationPlayer = room._player
	pl.callback_mode_process = AnimationMixer.ANIMATION_CALLBACK_MODE_PROCESS_MANUAL
	var kinds = JSON.parse_string(FileAccess.get_file_as_string("res://kinds.json"))
	var colors = {"pauldron": Color.GREEN, "cuirass": Color.YELLOW, "greave": Color.RED, "footwear": Color.WHITE}
	for n in room.get_children():
		if n is CanvasLayer or (not replay and n is MeshInstance3D and n.mesh is PlaneMesh):
			n.visible = false
	if not replay:
		prepare_ids(room, kinds, colors)
	room._dist = room._h * 1.5
	room._cam.projection = Camera3D.PROJECTION_ORTHOGONAL
	room._cam.size = room._h * 1.65
	room._pitch = 0.04
	await capture(room, pl, sk, dest, log_file, picks, replay)

# //#GPT: color surfaces only for the ID pass.
func prepare_ids(room, kinds, colors):
	for env in room.find_children("*","WorldEnvironment",true,false):
		env.environment.background_mode = Environment.BG_COLOR
		env.environment.background_color = Color.MAGENTA
	for mi in room._model.find_children("*","MeshInstance3D",true,false):
		if not mi.has_meta("sf3d_piece"):
			paint(mi, Color.CYAN)
	for key in room._worn:
		for mi in room._worn[key]:
			paint(mi, colors.get(kinds.get(key,""),Color.BLACK))

# //#GPT: replay selected views with matching pose and projection.
func capture(room, pl: AnimationPlayer, sk, dest, log_file, picks, replay):
	var count := 0
	var written := 0
	for clip in pl.get_animation_list():
		if clip == "RESET":
			continue
		pl.play(clip, 0.0)
		var frames := ceili(pl.get_animation(clip).length * 30.0)
		for f in frames:
			pl.seek(f / 30.0, true)
			sk.force_update_all_bone_transforms()
			await process_frame
			room._target = room._bone_world(sk, "Hips")
			if not room._target.is_finite():
				quit(2)
				return
			for yaw in [170, 45, 290]:
				if replay and not picks.has(count):
					count += 1
					continue
				room._yaw = deg_to_rad(yaw)
				room._place_camera()
				await RenderingServer.frame_post_draw
				var name := ("%06d_view.png" if replay else "%06d.png") % count
				written += 1
				if root.get_texture().get_image().save_png(dest.path_join(name)) != OK:
					quit(3)
					return
				log_file.store_line(JSON.stringify({"clip":clip,"frame":f,"yaw":yaw,"file":name}))
				count += 1
		log_file.flush()
		print("QA_BATCH ", clip," ",frames," ",count)
	log_file.close()
	quit(0 if written > 0 and (not replay or written == picks.size()) else 4)
