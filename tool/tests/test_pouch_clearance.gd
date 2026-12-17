extends SceneTree
func _initialize():
	call_deferred("run")
# //#GPT: Use skinned hand and glove samples against the moving pouch's oriented bounds.
func run():
	var room = load("res://wardrobe.tscn").instantiate()
	root.add_child(room)
	await process_frame
	await process_frame
	var player: AnimationPlayer = room._player
	player.callback_mode_process = AnimationMixer.ANIMATION_CALLBACK_MODE_PROCESS_MANUAL
	var sk = room.Equip.skeleton_of(room._model)
	var d = room._worn.kit_belt[0].get_meta("sf3d_buckle_driver")
	var m = d.band.pouch
	var k = m.anchors.keys()[0]
	var state = m.anchors[k]
	var box := AABB()
	var first := true
	var basis := Basis(state.up.cross(state.out),state.up,state.out)
	for s in d.belt.mesh.get_surface_count():
		var a = d.belt.mesh.surface_get_arrays(s)
		for j in a[0].size():
			if a[Mesh.ARRAY_TEX_UV2][j].y<1.5:continue
			var v: Vector3 = basis.inverse()*(a[0][j]-state.point)/d.mm
			if first:box=AABB(v,Vector3.ZERO);first=false
			box=box.expand(v)
	print("BOX ",k," ",box," ",state.point," ",state.out)
	var ids = []
	for b in sk.get_bone_count():
		if "hand" in sk.get_bone_name(b).to_lower():ids.append(b)
	var samples := []
	var joints := {}
	for mi in room._model.find_children("*","MeshInstance3D",true,false)+sk.get_children():
		if not mi is MeshInstance3D or not mi.mesh or not mi.skin or not mi.visible:continue
		if mi.has_meta("sf3d_piece") and mi.get_meta("sf3d_kind","")!="glove":continue
		if mi.has_meta("sampled"):continue
		mi.set_meta("sampled",true)
		for s in mi.mesh.get_surface_count():
			var a = mi.mesh.surface_get_arrays(s)
			for j in a[0].size():
				var links = d.binding(mi,a,j)
				var hand := false
				for link in links:
					if link[0] in ids and link[2]>0.2:hand=true
				if not hand:continue
				for link in links:
					joints[link[0]]=Transform3D.IDENTITY
					link[1]=link[1]*a[0][j]
				samples.append(links)
	print("SAMPLES ",samples.size())
	var ok := not samples.is_empty()
	for kind in ["walk","run"]:
		var found := ""
		for clip in player.get_animation_list():
			if kind in clip.to_lower() and (found == "" or clip.length()<found.length()): found = clip
		player.get_animation(found).loop_mode = Animation.LOOP_LINEAR
		player.play(found,0.0)
		player.seek(0,true)
		var count := 0
		var worst := INF
		for n in 90:
			player.advance(1.0/30)
			sk.force_update_all_bone_transforms()
			d.drive()
			var tr = d.belt.transform.affine_inverse()*d.pose(state.skin)
			var a = state.phase*32
			var pos = tr*state.point+d.band.offsets[int(a)%32].lerp(d.band.offsets[(int(a)+1)%32],a-floor(a))
			var r = m.rotations[k]
			var inv = (Basis(Quaternion(r.x,r.y,r.z,r.w))*tr.basis*basis).inverse()
			var dist := INF
			var near := Vector3.ZERO
			for b in joints:joints[b]=sk.get_bone_global_pose(b)
			var local = d.belt.transform.affine_inverse()
			for links in samples:
				var point := Vector3.ZERO
				for link in links:point+=(joints[link[0]]*link[1])*link[2]
				var p = inv*(local*point-pos)/d.mm
				var sep = (p-box.get_center()).abs()-box.size*0.5
				var gap = sep[sep.max_axis_index()]
				if gap<dist:dist=gap;near=p
			worst=minf(dist,worst)
			if dist < 0:
				count+=1
				if count==1:print("HIT ",kind," ",n," ",near," ",dist)
		print("CONTACT ",kind," ",count," ",worst)
		ok = ok and count==0
	quit(0 if ok else 1)
