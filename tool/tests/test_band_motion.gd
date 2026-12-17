extends SceneTree
const E = preload("res://sf3d_equip.gd")

func _initialize():
	call_deferred("test")

# //#GPT: The flap, pouch and studs should use exactly the same attachment as one strap sample.
func inspect_mesh(belt: MeshInstance3D,driver) -> bool:
	var attachments := {}
	var strap := {}
	var count := 0
	var leather := {}
	var seam := {}
	for s in belt.mesh.get_surface_count():
		var a := belt.mesh.surface_get_arrays(s)
		if a[Mesh.ARRAY_TEX_UV2] == null: return false
		var uv: PackedVector2Array = a[Mesh.ARRAY_TEX_UV2]
		for i in uv.size():
			if uv[i].y < 0.5: continue
			var key := uv[i].x
			var links: Array = driver.binding(belt,a,i)
			if links.is_empty(): return false
			if uv[i].y > 1.5:
				if attachments.has(key) and attachments[key] != links: return false
				attachments[key] = links
				if not seam.has(key): seam[key] = []
				seam[key].append(a[Mesh.ARRAY_VERTEX][i])
				count += 1
			else:
				if not strap.has(key): strap[key] = []
				strap[key].append(links)
				if not leather.has(key): leather[key] = []
				leather[key].append(a[Mesh.ARRAY_VERTEX][i])
	for key in attachments:
		if not strap.has(key) or not attachments[key] in strap[key]: return false
		var gap := INF
		for i in leather[key].size():
			if strap[key][i] != attachments[key]: continue
			for p in seam[key]:
				gap = minf(gap,leather[key][i].distance_to(p))
		print("MOUNT_SEAM ",gap/driver.band.mm)
		if gap > 1.5*driver.band.mm: return false
	print("MOUNT ",attachments.size()," vertices ",count," sectors ",driver.band.sections.size())
	return attachments.size() == 1 and count == 188 and driver.band.sections.size() >= 24

func test():
	var room = load("res://wardrobe.tscn").instantiate()
	root.add_child(room)
	await process_frame
	await process_frame
	var belt = room._worn["kit_belt"][0]
	var driver = belt.get_meta("sf3d_buckle_driver")
	var ok := inspect_mesh(belt,driver)
	var player: AnimationPlayer = room._player
	var sk := E.skeleton_of(room._model)
	var peak := 0.0
	var change := 0.0
	var tested := 0
	var previous := PackedVector3Array()
	for clip in player.get_animation_list():
		if clip == "RESET": continue
		player.play(clip,0.0)
		player.pause()
		for t in [0.25,0.5,0.75]:
			player.seek(player.current_animation_length*t,true)
			sk.force_update_all_bone_transforms()
			await process_frame
			var now: PackedVector3Array = driver.band.offsets.duplicate()
			driver.drive()
			ok = ok and now.size() == 32 and now == driver.band.offsets
			for i in now.size():
				ok = ok and now[i].is_finite()
				peak = maxf(peak,now[i].length()/driver.band.mm)
				if previous.size() == now.size():
					change = maxf(change,previous[i].distance_to(now[i]))
			previous = now
			tested += 1
		if tested >= 24: break
	ok = ok and change>0 and peak <= 24.01
	print("MOTION ",tested," peak ",peak," change ",change," ok ",ok)
	quit(0 if ok else 1)
