extends SceneTree
## Run in a generated wardrobe containing cuirass_plate_mail with -- --lining --novolume.
const E = preload("res://sf3d_equip.gd")

# //#GPT: sample after setup and after explicitly restoring the skeleton.
func _initialize():
	call_deferred("test")

# //#GPT: the wardrobe may add shaders, but must preserve the exported geometry and skin weights.
func test():
	var room = load("res://wardrobe.tscn").instantiate()
	root.add_child(room)
	await process_frame
	var sk = E.skeleton_of(room._model)
	room._player.stop()
	sk.reset_bone_poses()
	sk.force_update_all_bone_transforms()
	await process_frame
	var tested := 0
	for group in room._worn.values():
		for mi in group:
			if mi.get_meta("sf3d_kind", "") != "cuirass":
				continue
			var original = load("res://wear_cuirass_plate_mail.glb").instantiate()
			var src = original.find_children("*","MeshInstance3D",true,false)[0].mesh
			for i in mi.mesh.get_surface_count():
				var a = mi.mesh.surface_get_arrays(i)
				var b = src.surface_get_arrays(i)
				for attr in [Mesh.ARRAY_VERTEX, Mesh.ARRAY_BONES, Mesh.ARRAY_WEIGHTS]:
					if a[attr] != b[attr]:
						printerr("CHANGED ",i," ",attr)
						quit(1)
						return
				tested += 1
			original.free()
	for i in sk.get_bone_count():
		if E.joint_motion(sk,i) > 0.00001:
			printerr("REST_MOTION ",sk.get_bone_name(i))
			quit(2)
			return
	var arm = E._bone_named(sk, "leftarm")
	sk.set_bone_pose_rotation(arm, sk.get_bone_pose_rotation(arm)*Quaternion(Vector3.RIGHT,0.5))
	if tested == 0 or E.joint_motion(sk,arm) < 0.99:
		quit(3)
		return
	print("REST_OK ",tested)
	quit()
