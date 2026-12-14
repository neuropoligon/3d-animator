extends SceneTree
## --headless --path <wardrobe> --script res://sf3d_pose_scan.gd -- <output.json>
const E = preload("res://sf3d_equip.gd")

# //#GPT: sample a separate instance so a scan never seeks the user's running clip.
func _initialize() -> void:
	call_deferred("scan")

# //#GPT: rank real poses at 30 Hz by bend, keeping side and exact clip time.
func scan() -> void:
	var room = load("res://wardrobe.tscn").instantiate()
	root.add_child(room)
	await process_frame
	var sk := E.skeleton_of(room._model)
	var pl: AnimationPlayer = room._player
	if not sk or not pl or OS.get_cmdline_user_args().is_empty():
		quit(2)
		return
	pl.callback_mode_process = AnimationMixer.ANIMATION_CALLBACK_MODE_PROCESS_MANUAL
	var pelvis := E._bone_named(sk,"hips")
	var chains := {}
	for side in ["left","right"]:
		for spec in [["arm","forearm","hand"],["upleg","leg","foot"],["spine","upleg","leg"],["spine","arm","forearm"]]:
			var ids := PackedInt32Array()
			for name in spec:
				ids.append(E._bone_named(sk,name if name=="spine" else side+name))
			if not ids.has(-1):
				chains[side+spec[1]] = ids
	var report := {"hz":30,"samples":0,"clips":{}}
	for clip in pl.get_animation_list():
		if clip == "RESET": continue
		var peaks := {}
		pl.play(clip,0.0)
		var duration := pl.get_animation(clip).length
		for f in range(ceili(duration*30.0)):
			pl.seek(f/30.0,true)
			sk.force_update_all_bone_transforms()
			report.samples += 1
			for key in chains:
				var ids: PackedInt32Array = chains[key]
				var a := sk.get_bone_global_pose(ids[0]).origin
				var b := sk.get_bone_global_pose(ids[1]).origin
				var c := sk.get_bone_global_pose(ids[2]).origin
				var axis := b-a
				if pelvis >= 0 and (key.ends_with("upleg") or key in ["leftarm","rightarm"]):
					axis = sk.get_bone_global_pose(pelvis).origin - a
				var bend := rad_to_deg(axis.angle_to(c-b))
				if not peaks.has(key) or peaks[key].degrees < bend:
					peaks[key] = {"degrees":bend,"frame":f,"seconds":f/30.0}
		report.clips[clip] = peaks
	var file := FileAccess.open(OS.get_cmdline_user_args()[0],FileAccess.WRITE)
	if not file or chains.is_empty() or report.samples == 0:
		quit(3)
		return
	file.store_string(JSON.stringify(report,"  "))
	file.close()
	print("SF3D_POSES ", report.clips.size()," ",report.samples," ",chains.size())
	pl.stop()
	room.queue_free()
	await process_frame
	await process_frame
	quit()
