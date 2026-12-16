extends SceneTree
# Run with --headless --path <isolated wardrobe> --script <absolute path> -- --lining

func _initialize():
	run.call_deferred()

# //#GPT: Compare actual imported positions across material seams.
func points(group):
	var v = PackedVector3Array()
	for mi in group:
		for s in mi.mesh.get_surface_count():
			v.append_array(mi.mesh.surface_get_arrays(s)[Mesh.ARRAY_VERTEX])
	return v

# //#GPT: Check normals from actual reindexed vertices, including both sides of each plate.
func flipped(mi):
	if not mi.has_meta("sf3d_clearance_base"): return 0
	var base = mi.get_meta("sf3d_clearance_base")
	var count := 0
	for s in mi.mesh.get_surface_count():
		var vertices = mi.mesh.surface_get_arrays(s)
		var prev = base.surface_get_arrays(s)[Mesh.ARRAY_VERTEX]
		var now = vertices[Mesh.ARRAY_VERTEX]
		var idx = vertices[Mesh.ARRAY_INDEX]
		for k in range(0, idx.size(), 3):
			var a = idx[k]
			var b = idx[k+1]
			var c = idx[k+2]
			var n = (prev[b]-prev[a]).cross(prev[c]-prev[a])
			if n.dot((now[b]-now[a]).cross(now[c]-now[a])) < 0:
				if count == 0:
					print("LEG_TRIANGLE ", prev[a], prev[b], prev[c], " -> ", now[a], now[b], now[c])
				count += 1
	return count

# //#GPT: Every active neighbour must have its own reversible effect.
func run():
	var room = load("res://wardrobe.tscn").instantiate()
	root.add_child(room)
	await process_frame
	await process_frame
	var checked := 0
	for name in room._worn:
		var path = "res://wear_" + name + ".clearance.json"
		if not FileAccess.file_exists(path): continue
		var data = JSON.parse_string(FileAccess.get_file_as_string(path))
		if name.begins_with("glove"): continue
		var group = room._worn[name]
		for mi in group:
			var count = flipped(mi)
			print("LEG_FLIPS ", name, " ", count)
			if count:
				quit(3)
				return
		var neighbours := []
		if data.has("profiles"):
			neighbours = data.profiles.keys()
		elif data.has("pairs"):
			neighbours = data.pairs.keys()
		elif data.has("rim") and data.outer != "":
			neighbours.append(data.outer)
		else:
			continue
		var on = points(group)
		for other in neighbours:
			room.Equip.show(room._worn[other], false)
		for mi in group:
			# //#GPT: Pressed clothing can acquire a different underlying mesh after a toggle.
			var expected = mi.get_meta("sf3d_press_out") if mi.has_meta("sf3d_press_out") else mi.get_meta("sf3d_clearance_base", mi.mesh)
			if mi.mesh != expected:
				push_error(name + " failed base restore")
				quit(1)
				return
		# //#GPT: Isolate each support. A thicker neighbour may dominate when both are worn.
		var off = points(group)
		for other in neighbours:
			room.Equip.show(room._worn[other], true)
			var single = points(group)
			room.Equip.show(room._worn[other], false)
			if single == off or points(group) != off:
				push_error(name + " failed toggle " + other)
				quit(1)
				return
			print("RIM_TOGGLE_OK ", name, " ", other)
			checked += 1
		for other in neighbours:
			room.Equip.show(room._worn[other], true)
		if points(group) != on:
			push_error(name + " accumulated offsets")
			quit(1)
			return
	print("RIM_TOGGLE_COUNT ", checked)
	quit(0 if checked else 2)
