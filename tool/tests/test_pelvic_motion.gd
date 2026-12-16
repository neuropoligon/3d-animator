extends SceneTree
# Run with --headless --path <isolated wardrobe> --script <absolute path> -- --lining

func _initialize():
	run.call_deferred()

# //#GPT: Isolate root rotation, one hip, and visibility changes without animation blending.
func run():
	var room = load("res://wardrobe.tscn").instantiate()
	root.add_child(room)
	await process_frame
	await process_frame
	var checked := 0
	for group in room._worn.values():
		for mi in group:
			if mi.get_meta("sf3d_kind", "") != "trousers": continue
			for driver in mi.get_children():
				if not driver.has_method("update_mail") or driver.layers.is_empty(): continue
				var rig: Skeleton3D = driver.rig
				var mat: ShaderMaterial = driver.surfaces[0]
				rig.reset_bone_poses()
				rig.set_bone_pose_rotation(driver.hips,Quaternion(Vector3.UP,0.7)*rig.get_bone_pose_rotation(driver.hips))
				driver.update_mail()
				var rest: Vector3 = mat.get_shader_parameter("sf_flex")
				if rest.x != 0.0 or rest.y != 0.0 or rest.z <= 0.0:
					quit(2)
					return
				var thigh: int = driver.thighs[0]
				rig.set_bone_pose_rotation(thigh,Quaternion(Vector3.RIGHT,0.65)*rig.get_bone_pose_rotation(thigh))
				driver.update_mail()
				var active: Vector3 = mat.get_shader_parameter("sf_flex")
				if active.x < 0.99 or active.y != 0.0:
					quit(3)
					return
				for layer in driver.layers: layer.visible = false
				if mat.get_shader_parameter("sf_flex") != Vector3.ZERO:
					quit(4)
					return
				for layer in driver.layers: layer.visible = true
				if mat.get_shader_parameter("sf_flex") != active:
					quit(5)
					return
				checked += 1
	print("PELVIS_TOGGLE_OK ",checked)
	quit(0 if checked > 0 else 1)
