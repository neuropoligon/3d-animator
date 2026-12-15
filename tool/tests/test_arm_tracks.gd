extends SceneTree
## Generated motion preview with the fitted mail cuirass. Run with -- --lining --novolume
const E = preload("res://sf3d_equip.gd")

func _initialize():
	call_deferred("test")

# //#GPT: compare the original GLB and the live player through repeated dress/undress cycles.
func test():
	var room = load("res://wardrobe.tscn").instantiate()
	root.add_child(room)
	await process_frame
	var player = room._player
	var sk = E.skeleton_of(room._model)
	var hand = E._bone_named(sk, "lefthand")
	var chest = room._worn.cuirass_plate_mail
	var clean = room.character.instantiate()
	root.add_child(clean)
	var raw = clean.find_children("*","AnimationPlayer",true,false)[0]
	var raw_sk = E.skeleton_of(clean)
	var count := 0
	var max_error := 0.0
	for pl in [player,raw]:
		pl.callback_mode_process = AnimationMixer.ANIMATION_CALLBACK_MODE_PROCESS_MANUAL
		pl.play("Drink",0.0)
	for f in 134:
		for pl in [player,raw]:
			pl.seek(f/30.0,true)
		var a = sk.get_bone_global_pose(hand)
		var b = raw_sk.get_bone_global_pose(hand)
		max_error = maxf(max_error,a.basis.get_rotation_quaternion().angle_to(b.basis.get_rotation_quaternion()))
		if a.origin.distance_to(b.origin)>0.001:
			count += 1
		if f == 87:
			print("WRIST ",a.origin.distance_to(b.origin))
			if a.origin.distance_to(b.origin)<0.04:
				quit(1)
				return
			for i in 3:
				E.show(chest,false)
				if not sk.get_bone_global_pose(hand).is_equal_approx(b):
					printerr("RESTORE_FAILED ",sk.get_bone_global_pose(hand)," ",b)
					quit(2)
					return
				E.show(chest,true)
				if not sk.get_bone_global_pose(hand).is_equal_approx(a):
					quit(3)
					return
	if count<80 or max_error>0.005:
		printerr("HAND_FAILED ",count," ",max_error)
		quit(4)
		return
	var checked := 0
	var max_shift := 0.0
	for clip in player.get_animation_list():
		if clip == "RESET":
			continue
		for pl in [player,raw]:
			pl.play(clip,0.0)
		for f in ceili(player.get_animation(clip).length*30):
			for pl in [player,raw]:
				pl.seek(f/30.0,true)
			for side in ["lefthand","righthand"]:
				var j = E._bone_named(sk,side)
				var a = sk.get_bone_global_pose(j)
				var b = raw_sk.get_bone_global_pose(j)
				max_error = maxf(max_error,a.basis.get_rotation_quaternion().angle_to(b.basis.get_rotation_quaternion()))
				if clip != "Drink":
					max_shift = maxf(max_shift,a.origin.distance_to(b.origin))
			checked += 1
	print("ARM_TRACKS_OK ",count," ",max_error," ",max_shift," ",checked)
	if max_error > 0.005 or max_shift > 0.001:
		quit(5)
		return
	quit()
