extends SceneTree
## Generated wardrobe with two independent thigh and shin shells and GuardRun.
const Knee=preload("res://sf3d_knee.gd")

# //#GPT: read the same joint locations as the live driver.
func skel_position(d, index:int) -> Vector3:
	return d.rig.get_bone_global_pose(d.bones[index]).origin

func _initialize():
	run.call_deferred()

# //#GPT: verify that playback, hiding either plate, and seeking cannot stack corrections.
func run():
	var room=load("res://wardrobe.tscn").instantiate()
	root.add_child(room)
	for i in 4:await process_frame
	var drivers=room.get_children().filter(func(node):return node.get_script()==Knee)
	if drivers.size()!=2:quit(1);return
	# //#GPT: test the measured threshold, including a bent bind pose and absent rims.
	for d in drivers:
		if not is_finite(d.onset) or d.onset<=d.rest_bend:quit(8);return
		if Knee.response(d.rest_bend,d.rest_bend,d.onset)!=0.:quit(9);return
		if Knee.response(d.onset,d.rest_bend,INF)!=0.:quit(10);return
		if Knee.response(d.onset,d.rest_bend,d.onset+deg_to_rad(10.))!=0.:quit(11);return
		if Knee.response(d.onset,d.rest_bend,d.onset)<=0.:quit(12);return
	var player=room._player
	player.speed_scale=0.
	var counts=[0,0]
	for clip in ["GuardRun","GuardIdle","GuardRun"]:
		player.play(clip,0.)
		for frame in 12:
			player.seek(player.get_animation(clip).length*frame/11.,true)
			for i in 2:await process_frame
			for i in 2:
				var d=drivers[i]
				var mat=d.materials[0][0]
				var gain=mat.get_shader_parameter("sf_knee_gain")
				if not is_finite(gain) or gain<0 or gain>1:quit(2);return
				var center=skel_position(d,1)
				var angle=(skel_position(d,0)-center).angle_to(center-skel_position(d,2))
				if not is_equal_approx(gain,Knee.response(angle,d.rest_bend,d.onset)):quit(3);return
				if gain<.8:continue
				counts[i]+=1
				var axis=mat.get_shader_parameter("sf_knee_axis")
				var other=d.materials.back()[0].get_shader_parameter("sf_knee_axis")
				if not axis.is_normalized() or not axis.is_equal_approx(-other):quit(4);return
				for mi in d.pair:
					mi.visible=false
					if mat.get_shader_parameter("sf_knee_gain")!=0.:quit(5);return
					mi.visible=true
					if not is_equal_approx(mat.get_shader_parameter("sf_knee_gain"),gain):quit(6);return
	if counts.min()==0:quit(7);return
	print("KNEE_TOGGLE_OK ",counts)
	quit()
