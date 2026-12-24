extends SceneTree
## Run in a generated GreatSlash wardrobe containing a rigid paired pauldron.
const Driver = preload("res://sf3d_head_clearance.gd")
const Equip = preload("res://sf3d_equip.gd")

func _initialize():
	run.call_deferred()

# //#GPT: enforce a single transform per plate and priority of authored rotations.
func run():
	var room = load("res://wardrobe.tscn").instantiate()
	root.add_child(room)
	for i in 4:await process_frame
	var candidates = room.get_children().filter(func(n): return n.get_script()==Driver and not n.mounts.is_empty())
	if candidates.size()!=1:
		printerr("Expected one shared pauldron driver")
		quit(1)
		return
	var d = candidates[0]
	var sk = Equip.skeleton_of(room._model)
	var player = room._player
	player.speed_scale=0.0
	player.play("GreatSlash",0.0)
	var saved=[]
	for frame in [17,0,17]:
		player.seek(frame/30.0,true)
		sk.force_update_all_bone_transforms()
		for j in 3:await process_frame
		var mat = d.surfaces[0][0]
		var offset:Vector3 = mat.get_shader_parameter("sf_head_clearance")
		var turn:Vector3 = mat.get_shader_parameter("sf_cap_turn")
		if not offset.is_finite() or not turn.is_finite() or (frame==17 and (turn.length()<.05 or offset.length()<.001)):
			printerr("Missing live rotation")
			quit(2)
			return
		saved.append([offset,turn])
	if not saved[0][0].is_equal_approx(saved[2][0]) or not saved[0][1].is_equal_approx(saved[2][1]):
		quit(3)
		return
	if not check_rim(d,sk):
		printerr("Invalid rim correction or hidden layer influence")
		quit(5)
		return
	if player.has_animation("GreatCast"):
		player.play("GreatCast",0.0)
		for time in [1.54,1.95]:
			player.seek(time,true)
			sk.force_update_all_bone_transforms()
			for j in 3:await process_frame
			if not check_overhead(d,sk):
				printerr("Raised shoulder lost its plate at ",time)
				quit(6)
				return
		print("OVERHEAD_OK ",d.mounts.size())
		player.play("GreatSlash",0.0)
		player.seek(17/30.0,true)
		sk.force_update_all_bone_transforms()
		for j in 3:await process_frame
	d.chest=room._worn.cuirass[0]
	var zero=[0,0,0]
	var fixed=[0,0,0,0,.14,0]
	d.paired={"GreatSlash":{"start":0,"fps":30,"offsets":[[zero,zero]],"hinges":[[fixed,fixed]]}}
	for enabled in [true,false,true]:
		d.chest.visible=enabled
		d._process(0.0)
		for surface in d.surfaces:
			var turn=surface[0].get_shader_parameter("sf_cap_turn")
			if not turn.is_equal_approx(Vector3(0,.14 if enabled else 0.,0)):
				printerr("Baked track changed")
				quit(4)
				return
	print("LIVE_PLATE_OK ",saved)
	quit()

# //#GPT: compare the same pose with obstacles visible, hidden and absent.
func check_rim(d,sk):
	var moved=false
	var covered=false
	for side in d.mounts:
		var m=d.mounts[side]
		if m.maps.is_empty() or m.points.is_empty():return false
		var states={}
		for layer in m.maps:states[layer[0]]=layer[0].visible
		var samples=[]
		for mode in 4:
			var test=m.duplicate()
			if mode==1:
				for item in states:item.visible=false
			if mode==2:test.maps=[]
			if mode==3:
				for item in states:item.visible=states[item]
				test.maps=m.maps.filter(func(layer):return layer[0].get_meta("sf3d_kind","")!="cuirass")
			var shifts=[Vector3.ZERO,Vector3.ZERO]
			var turns=[Vector3.ZERO,Vector3.ZERO]
			preload("res://sf3d_shoulder.gd").follow(sk,test,side,shifts,[Vector3.ZERO,Vector3.ZERO],turns)
			var t:Vector3=turns[side]
			samples.append([shifts[side],Quaternion(t.normalized(),t.length()) if t.length()>.00001 else Quaternion.IDENTITY])
		for item in states:item.visible=states[item]
		if not samples[1][0].is_equal_approx(samples[2][0]) or not samples[1][1].is_equal_approx(samples[2][1]):return false
		var shift=samples[0][0].distance_to(samples[2][0])
		# Combined bounds for lateral pressure and the perpendicular armhole correction.
		var limit=sqrt(.265*.265+.115*.115*(1.0+.42*.42))
		if shift>minf(m.length,m.span)*limit+.00001 or samples[0][1].angle_to(samples[2][1])>.201:return false
		moved=moved or shift>.00001
		var torso=sk.get_bone_global_pose(m.chest)*sk.get_bone_global_rest(m.chest).affine_inverse()
		var up=torso.basis.y.normalized()
		var drop=up.dot(samples[3][0]-samples[0][0])
		if drop<-.00001 or drop>minf(m.length,m.span)*.115+.00001:return false
		covered=covered or drop>.00001
	return moved and covered

# //#GPT: measure the actual transformed cap centre relative to each raised arm socket.
func check_overhead(d,sk):
	var tested=0
	for panel in d.panels:
		var side=panel[1]
		if not d.mounts.has(side):continue
		var m=d.mounts[side]
		var torso=sk.get_bone_global_pose(m.chest)*sk.get_bone_global_rest(m.chest).affine_inverse()
		var up=torso.basis.y.normalized()
		var upper=sk.get_bone_global_pose(m.arm)
		var axis=(sk.get_bone_global_pose(m.elbow).origin-upper.origin).normalized()
		if up.dot(upper.origin-torso*m.start)<.65*m.length or axis.dot(up)<.35:continue
		var collar=sk.get_bone_global_pose(m.clav)*sk.get_bone_global_rest(m.clav).affine_inverse()
		var arm=upper*sk.get_bone_global_rest(m.arm).affine_inverse()
		var center=(collar*m.centre).lerp(arm*m.centre,m.ratio)
		var delta=panel[0].get_meta("sf3d_panel_pose")*center-upper.origin
		if not delta.is_finite() or absf(delta.dot(up))>.29*m.length:return false
		# //#GPT: the back of a raised arm must remain covered beside the helmet.
		var front=torso.basis.z.normalized()
		if axis.dot(front)>.75 and up.dot(upper.origin-torso*m.start)>.68*m.length:
			var rear=(up*axis.dot(front)-front*axis.dot(up)).normalized()
			if delta.dot(rear)<.10*minf(m.span,m.length):return false
		tested+=1
	return tested==2
