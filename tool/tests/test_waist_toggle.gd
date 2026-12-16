extends SceneTree
# Run with --headless --path <fitted project> --script <test> -- --lining

func _initialize():
	run.call_deferred()

func count_indices(parts):
	var count := 0
	for part in parts:
		for s in part.mesh.get_surface_count():
			count += part.mesh.surface_get_array_index_len(s)
	return count

# //#GPT: Hide only covered cloth and restore it without modifying the boot mask.
func run():
	var room = load("res://wardrobe.tscn").instantiate()
	root.add_child(room)
	await process_frame
	await process_frame
	var kinds = JSON.parse_string(FileAccess.get_file_as_string("res://kinds.json"))
	var under = JSON.parse_string(FileAccess.get_file_as_string("res://under.json"))
	var checks := 0
	for lo in under:
		for up in under[lo]:
			if kinds[up] != "brayette" or kinds[lo] not in ["undercloth","trousers"]: continue
			var pieces = room._worn[lo]
			var layer = room._worn[up]
			var covered = count_indices(pieces)
			room.Equip.show(layer,false)
			var full = count_indices(pieces)
			room.Equip.show(layer,true)
			if covered <= 0 or full <= covered or count_indices(pieces) != covered:
				push_error("Waist coverage did not restore: "+lo)
				quit(2)
				return
			print("WAIST_TOGGLE_OK ",lo," ",covered," ",full)
			checks += 1
	quit(0 if checks else 3)
