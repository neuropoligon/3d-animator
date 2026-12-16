extends SceneTree
## Generated wardrobe with boot, greave, character_hero_03 and cuirass_plate_mail. Run with -- --lining.
const E = preload("res://sf3d_equip.gd")

# //#GPT: count the actual lining geometry after each equipment change.
func count_band(body: MeshInstance3D) -> int:
	var total := 0
	for s in body.mesh.get_surface_count():
		if body.mesh.surface_get_name(s) == "SF3D_Lining":
			total += body.mesh.surface_get_array_index_len(s)
	return total

# //#GPT: test the merged ankle cut and restoration with the real wardrobe.
func _initialize():
	call_deferred("test")

# //#GPT: verify both removal orders and the full mesh after taking everything off.
func test():
	# //#GPT: The same item must own the complete face, including shared boundary vertices.
	var owners = [[1,2],[1],[2]]
	if E._covered_face(owners,0,1,2):
		quit(5)
		return
	owners[2].append(1)
	if not E._covered_face(owners,0,1,2):
		quit(6)
		return
	var room = load("res://wardrobe.tscn").instantiate()
	root.add_child(room)
	await process_frame
	# //#GPT: Isolate these four masks even when the fixture also wears a belt.
	for item in room._worn:
		if item not in ["character_hero_03", "cuirass_plate_mail", "boot", "greave"]:
			E.show(room._worn[item], false)
	var body = E._skin_mesh(room._model)
	var full = body.get_meta("sf3d_body_mesh")
	var both = count_band(body)
	# //#GPT: A standalone pauldron must retain the textured sleeve at the shoulder cut.
	E.show(room._worn.cuirass_plate_mail, false)
	var sleeve := 0
	for s in body.mesh.get_surface_count():
		if body.mesh.surface_get_name(s) == "SF3D_Lining":
			var mat = body.mesh.surface_get_material(s)
			if mat is StandardMaterial3D and mat.vertex_color_use_as_albedo:
				sleeve += body.mesh.surface_get_array_index_len(s)
	if sleeve == 0:
		printerr("PAULDRON_SEAM_MISSING")
		quit(4)
		return
	print("PAULDRON_SEAM_OK ", sleeve)
	E.show(room._worn.cuirass_plate_mail, true)
	var counts := []
	for nm in ["character_hero_03", "cuirass_plate_mail", "boot", "greave"]:
		E.show(room._worn[nm], false)
		counts.append(count_band(body))
	if body.mesh != full or counts.back() != 0:
		printerr("BODY_RESTORE_FAILED ", counts)
		quit(1)
		return
	# //#GPT: Each cuff must add a seam on its own and restore the same source resource.
	for nm in ["bracer","cuisse"]:
		if not room._worn.has(nm): continue
		E.show(room._worn[nm], true)
		var cuff := count_band(body)
		E.show(room._worn[nm], false)
		if cuff <= 0 or body.mesh != full:
			printerr("CUFF_FAILED ",nm," ",cuff)
			quit(7)
			return
		print("CUFF_OK ",nm," ",cuff)
	E.show(room._worn.boot, true)
	var boot = count_band(body)
	E.show(room._worn.greave, true)
	var pair = count_band(body)
	E.show(room._worn.greave, false)
	if boot <= 0 or counts[2] <= 0 or pair <= maxi(boot, counts[2]) or count_band(body) != boot:
		printerr("SEAM_FAILED ", counts, " ", boot, " ", pair)
		quit(2)
		return
	for nm in ["greave", "cuirass_plate_mail", "character_hero_03"]:
		E.show(room._worn[nm], true)
	if count_band(body) != both:
		printerr("PAIR_RESTORE_FAILED")
		quit(3)
		return
	print("SEAM_OK ", both, " ", counts, " ", boot, " ", pair)
	quit()
