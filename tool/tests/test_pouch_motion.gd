extends SceneTree

func _initialize():
	call_deferred("test")

# //#GPT: Use the actual locomotion clips. Scrubbing, pausing and replay must not integrate extra time.
func test():
	var room = load("res://wardrobe.tscn").instantiate()
	root.add_child(room)
	await process_frame
	await process_frame
	var player: AnimationPlayer = room._player
	player.callback_mode_process = AnimationMixer.ANIMATION_CALLBACK_MODE_PROCESS_MANUAL
	var sk = room.Equip.skeleton_of(room._model)
	var belt = room._worn.kit_belt[0]
	var driver = belt.get_meta("sf3d_buckle_driver")
	var motion = driver.band.pouch
	if motion.anchors.size() != 1:
		quit(2)
		return
	var k: int = motion.anchors.keys()[0]
	var ok := true
	var tested := 0
	for kind in ["walk","run"]:
		var found := ""
		for clip in player.get_animation_list():
			if kind in clip.to_lower() and (found == "" or clip.length()<found.length()): found = clip
		if found == "": continue
		var anim := player.get_animation(found)
		var loop := anim.loop_mode
		anim.loop_mode = Animation.LOOP_LINEAR
		player.play(found,0.0)
		player.seek(0,true)
		var peak := 0.0
		var largest := 0.0
		var previous := Quaternion.IDENTITY
		var total := 0.0
		for i in 121:
			player.advance(1.0/60)
			sk.force_update_all_bone_transforms()
			driver.drive()
			var rot: Vector4 = motion.rotations[k]
			var q := Quaternion(rot.x,rot.y,rot.z,rot.w)
			peak = maxf(peak,rad_to_deg(q.get_angle()))
			largest = maxf(largest,rad_to_deg(previous.angle_to(q)))
			total += previous.angle_to(q)
			ok = ok and q.is_normalized() and q.is_finite()
			previous = q
		player.pause()
		var paused: Vector4 = motion.rotations[k]
		driver.drive()
		ok = ok and paused.is_equal_approx(motion.rotations[k])
		player.seek(anim.length*0.36,true)
		sk.force_update_all_bone_transforms()
		driver.drive()
		var reset: Vector4 = motion.rotations[k]
		ok = ok and reset == Vector4(0,0,0,1) and peak>0.1 and peak<19.0 and largest < 6.0
		print("SWING ",found," peak ",peak," max_step ",largest," travel ",rad_to_deg(total)," reset ",reset)
		anim.loop_mode = loop
		tested += 1
	print("POUCH_TEST ",tested," ok ",ok)
	quit(0 if ok and tested == 2 else 1)
