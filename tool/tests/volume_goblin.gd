extends SceneTree
## Run in the generated goblin wardrobe with -- --lining --off=greave.
# //#GPT: let the loaded scene finish binding its meshes.
func _initialize():
	call_deferred("test")

# //#GPT: check actual shape weights and mesh swaps in a deep hip bend.
func test():
	var room=load("res://wardrobe.tscn").instantiate()
	root.add_child(room)
	await process_frame
	var sk=room.Equip.skeleton_of(room._model)
	var driver=sk.get_meta("sf3d_volume_driver")
	var body=room.Equip._skin_mesh(room._model)
	var gear=room._worn["cuirass_plate_mail"]
	var pl=room._player
	pl.callback_mode_process=AnimationMixer.ANIMATION_CALLBACK_MODE_PROCESS_MANUAL
	pl.play("SitIdle",0.0)
	pl.seek(29/30.0,true)
	sk.force_update_all_bone_transforms()
	await process_frame
	for state in [true,false,true]:
		room.Equip.show(gear,state)
		await process_frame
		for mi in [body,gear[0]]:
			var slot=mi.find_blend_shape_by_name("SF3D_Volume_leftupleg")
			if slot<0 or mi.get_blend_shape_value(slot)<0.85:
				printerr("LOST VOLUME ",mi.name," ",state," ",slot)
				quit(1)
				return
	pl.stop()
	sk.reset_bone_poses()
	sk.force_update_all_bone_transforms()
	await process_frame
	for j in driver.joints:
		if j.value>0.001:
			quit(2)
			return
	print("VOLUME_RESTORE_OK")
	quit()
