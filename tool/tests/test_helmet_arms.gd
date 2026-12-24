extends SceneTree
## Generated wardrobe with -- --lining and at least one fitted helmet.
func _initialize():
	call_deferred("test")

# //#GPT: Verify wrist transforms, neck limit, and release after hiding the helmet.
func test():
	var room=load("res://wardrobe.tscn").instantiate()
	var helmets: Array[PackedScene]=[]
	var kinds=JSON.parse_string(FileAccess.get_file_as_string("res://kinds.json"))
	for scene in room.pieces:
		var key=scene.resource_path.get_file().get_basename().trim_prefix("wear_")
		if kinds.get(key)=="helmet":helmets.append(scene)
	room.pieces=helmets
	root.add_child(room)
	for i in 3:await process_frame
	var sk=room.Equip.skeleton_of(room._model)
	var driver=sk.get_node_or_null("SF3DHelmetArms")
	if not driver or driver.chains.size()!=2:quit(1);return
	driver.active=false
	print("shells ",driver.shells.size())
	var pl=room._player
	pl.callback_mode_process=AnimationMixer.ANIMATION_CALLBACK_MODE_PROCESS_MANUAL
	var count=0
	var worst=0.
	var max_turn=0.
	var max_tilt=0.
	if driver.neck<0:quit(5);return
	for group in room._worn.values():
		for mi in group:mi.visible=false
	for group in room._worn.values():
		sk.reset_bone_poses()
		var changes=0
		for mi in group:mi.visible=true
		for clip in pl.get_animation_list():
			if clip=="RESET":continue
			pl.play(clip,0.)
			for i in 16:
				pl.seek(i*pl.get_animation(clip).length/15.,true)
				sk.force_update_all_bone_transforms()
				var save={}
				var neck=sk.get_bone_pose_rotation(driver.neck)
				for chain in driver.chains:
					for bone in chain[0]:save[bone]=[sk.get_bone_pose(bone),sk.get_bone_global_pose(bone)]
				driver._process_modification()
				var tilt=neck.angle_to(sk.get_bone_pose_rotation(driver.neck))
				if not is_finite(tilt) or tilt>deg_to_rad(3.01):quit(6);return
				max_tilt=maxf(tilt,max_tilt)
				sk.set_bone_pose_rotation(driver.neck,neck)
				for chain in driver.chains:
					var ids=chain[0]
					var hand=sk.get_bone_global_pose(ids[3])
					var old=save[ids[3]][1]
					if not hand.is_finite():quit(2);return
					var span=sk.get_bone_rest(ids[2]).origin.length()
					worst=maxf(worst,hand.origin.distance_to(old.origin)/span)
					max_turn=maxf(max_turn,hand.basis.get_rotation_quaternion().angle_to(old.basis.get_rotation_quaternion()))
					if not save[ids[1]][1].origin.is_equal_approx(sk.get_bone_global_pose(ids[1]).origin):changes+=1
				for bone in save:
					sk.set_bone_pose_position(bone,save[bone][0].origin)
					sk.set_bone_pose_rotation(bone,save[bone][0].basis.get_rotation_quaternion())
				count+=1
		print("HELMET ",group[0].name," ",changes)
		if not changes:printerr("NO CONTACT")
		for mi in group:mi.visible=false
	pl.play("GreatCast",0.)
	pl.seek(2.03,true)
	sk.force_update_all_bone_transforms()
	var before=[]
	var original=sk.get_bone_pose_rotation(driver.neck)
	for chain in driver.chains:before.append(sk.get_bone_global_pose(chain[0][1]))
	driver._process_modification()
	for i in driver.chains.size():
		if not before[i].is_equal_approx(sk.get_bone_global_pose(driver.chains[i][0][1])):quit(3);return
	if not original.is_equal_approx(sk.get_bone_pose_rotation(driver.neck)):quit(7);return
	print("NECK_MAX_DEG ",rad_to_deg(max_tilt))
	print("HELMET_ARMS ",count," ",worst," ",max_turn)
	quit(0 if count>0 and worst<.002 and max_turn<.003 else 4)
