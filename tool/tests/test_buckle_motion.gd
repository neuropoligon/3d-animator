extends SceneTree
const E = preload("res://sf3d_equip.gd")

func _initialize():
	call_deferred("test")

# //#GPT: The same paused pose must yield the same contact after changing layers.
func test():
	var room = load("res://wardrobe.tscn").instantiate()
	root.add_child(room)
	await process_frame
	await process_frame
	var belt = room._worn.get(OS.get_environment("SF3D_TEST_BELT"),[])
	var chest = room._worn.get(OS.get_environment("SF3D_TEST_CHEST"),[])
	if belt.is_empty() or chest.is_empty() or not belt[0].has_meta("sf3d_buckle_driver"):
		push_error("Missing belt driver or reference support")
		quit(2)
		return
	var driver = belt[0].get_meta("sf3d_buckle_driver")
	var player: AnimationPlayer = room._player
	var sk := E.skeleton_of(room._model)
	var ok := true
	var tested := 0
	var peak := 0.0
	for clip in ["GreatSlash","Pickup","SeatedIdle"]:
		if not player.has_animation(clip): continue
		player.play(clip,0.0)
		player.pause()
		player.seek({"GreatSlash":10,"Pickup":72,"SeatedIdle":62}[clip]/30.0,true)
		sk.force_update_all_bone_transforms()
		await process_frame
		await process_frame
		var m: ShaderMaterial = driver.materials[0]
		var current: Vector4 = m.get_shader_parameter("buckle_shift")
		var shift := Vector3(current.x,current.y,current.z).length()/float(driver.mm)
		print("CONTACT ",clip," ",shift)
		peak = maxf(peak,shift)
		ok = ok and current.is_finite() and shift < 40.0
		driver.drive()
		ok = ok and current.is_equal_approx(m.get_shader_parameter("buckle_shift"))
		tested += 1
	var target: ShaderMaterial = driver.materials[0]
	var before: Vector4 = target.get_shader_parameter("buckle_shift")
	E.show(chest,false)
	var bare: Vector4 = target.get_shader_parameter("buckle_shift")
	E.show(chest,true)
	var after: Vector4 = target.get_shader_parameter("buckle_shift")
	ok = ok and tested > 0 and peak > 0.0 and bare == Vector4.ZERO and before.is_equal_approx(after)
	print("BUCKLE_PAUSED ",tested," bare ",bare," delta ",before.distance_to(after)," ok ",ok)
	quit(0 if ok else 1)
