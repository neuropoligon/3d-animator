extends SceneTree
## Generated wardrobe with cuisse, belt, cuirass and SitIdle. Use -- --lining.
const Buckle=preload("res://sf3d_buckle.gd")

func _initialize():
	call_deferred("test")

# //#GPT: The waist must react to pose and visibility without changing the bind pose.
func test():
	var room=load("res://wardrobe.tscn").instantiate()
	room.pieces=[] as Array[PackedScene]
	for key in ["cuirass","belt_knight3","cuisse"]:
		room.pieces.append(load("res://wear_"+key+".glb"))
	root.add_child(room)
	for i in 4:await process_frame
	var nodes=room.get_children().filter(func(n):return n.get_script()==Buckle.HipClearance)
	if nodes.size()!=1:quit(1);return
	var driver=nodes[0]
	if driver.targets.size()<2:quit(2);return
	var pl=room._player
	pl.speed_scale=0.
	pl.play("SitIdle",0.)
	pl.seek(1.52,true)
	for i in 3:await process_frame
	var held=driver.last_load
	# //#GPT: Both thigh envelopes must release in the bind pose and when unequipped.
	if driver.support.blend!=Vector2.ONE:quit(7);return
	for p in driver.support.planes:
		if not p.is_finite() or p.z<=-100 or p.w<=-100:quit(8);return
	if not held.is_finite() or held.x<.9 or held.z<.9:quit(3);return
	for pass_id in 2:
		room.Equip.show(room._worn.cuisse,false)
		for mat in driver.targets:
			if mat.get_shader_parameter("sf_thigh_mix")!=Vector2.ZERO:quit(9);return
			if mat.get_shader_parameter("sf_load")!=Vector3.ZERO:quit(4);return
		room.Equip.show(room._worn.cuisse,true)
		if not driver.last_load.is_equal_approx(held):quit(5);return
	pl.stop()
	driver.sk.reset_bone_poses()
	driver.sk.force_update_all_bone_transforms()
	driver.update()
	if driver.support.blend!=Vector2.ZERO:quit(10);return
	if driver.last_load!=Vector3.ZERO:quit(6);return
	print("HIP_CLEARANCE_OK ",held)
	quit()
