extends SceneTree
## Run in an exported wardrobe with mail, pauldrons and an animated character.
## godot --headless --path <export> --script res://test_mantle.gd -- --lining

func _initialize():
	call_deferred("run")

# //#GPT: A pause must freeze the hem, a seek must remove momentum, and
# toggling the plate must discard all contact samples from the old outfit.
func run():
	# //#GPT: A close arch limits expansion, removing it restores clearance.
	var fitter = load("res://sf3d_mantle_fit.gd").new()
	var probe := Vector3(.43,-.31,-.34)
	var bin := Vector2i(8,-10)
	fitter.surface[bin]=.33
	var open = fitter.offset(probe,true)
	assert(open.length()>.01)
	fitter.arch[bin]=.341
	assert(fitter.offset(probe,true).length()<open.length()*.1)
	fitter.arch[bin]=.58
	assert(fitter.offset(probe,true).is_equal_approx(open))
	var solver = load("res://sf3d_mantle.gd")
	var free = solver.rear_cut(1.0,Vector3.BACK*.12,Vector3.ZERO,1.0,Vector3.DOWN,0.0)
	var held = solver.rear_cut(1.0,Vector3.BACK*.12,Vector3.UP*.04,1.0,Vector3.DOWN,1.0)
	assert(free.y<0 and held.y>free.y and free.z>0 and held.z<.12)
	assert(solver.rear_cut(0.0,Vector3.BACK*.12,Vector3.ZERO,1.0,Vector3.DOWN,1.0)==Vector3.ZERO)
	assert(solver.rear_cut(1.0,Vector3.BACK*.24,Vector3.ZERO,2.0,Vector3.DOWN,0.0).is_equal_approx(free*2))
	var room = load("res://wardrobe.tscn").instantiate()
	root.add_child(room)
	await process_frame
	var d
	for child in room.get_children():
		if child.get_script()==load("res://sf3d_mantle.gd"): d=child
	assert(d and d.grid)
	var player: AnimationPlayer = room._player
	player.callback_mode_process=AnimationMixer.ANIMATION_CALLBACK_MODE_PROCESS_MANUAL
	player.speed_scale=0.0
	var label := ""
	for name in player.get_animation_list():
		if name!="RESET" and player.get_animation(name).length>.5:
			label=name
			break
	assert(label!="")
	player.play(label,0.0)
	d.set_process(false)
	var moving := false
	for i in 8:
		player.seek(i/30.0,true)
		await process_frame
		d._process(0.0)
		for v in d.vel:
			assert(v.is_finite())
			if v.length_squared()>1e-10: moving=true
	assert(moving)
	var frozen = d.moves.duplicate()
	d._process(.03)
	assert(frozen==d.moves)
	player.seek(0,true)
	await process_frame
	d._process(.03)
	for v in d.vel: assert(v==Vector3.ZERO)
	var count = d.state.size()
	var plates := []
	for part in d.pieces:
		if part.visible and part.get_meta("sf3d_kind")=="pauldron":
			plates.append(part)
			part.hide()
	assert(plates.size()>0)
	d._process(.03)
	assert(d.grid and d.state.size()==count-plates.size())
	assert(d.arch_driver.seats.is_empty())
	for sample in d.grid.samples: assert(sample[2].is_empty())
	for part in plates: part.show()
	d._process(.03)
	assert(d.grid and d.state.size()==count)
	assert(d.grid.samples.any(func(s): return not s[2].is_empty()))
	# //#GPT: Use the actual wardrobe toggle. Layer changes must not
	# accumulate offsets or require rebuilding a GLB.
	var backing := ""
	var shirt := ""
	var trousers: MeshInstance3D
	for name in room._worn:
		for part in room._worn[name]:
			var kind = part.get_meta("sf3d_kind","")
			if kind in ["hauberk","cuirass"] and part.visible: backing=name
			if kind=="undercloth" and part.visible: shirt=name
			if kind=="trousers" and part.visible: trousers=part
	assert(backing!="")
	# //#GPT: Hidden mail must never keep pressing another garment.
	var sleeve = d.sleeves.material
	if room._worn[backing][0].get_meta("sf3d_kind")=="hauberk":
		assert(sleeve and not d.sleeves.contacts.is_empty())
		# //#GPT: The fitted shoulder must release with either layer and never stack shaders.
		assert(not d.arch_driver.seats.is_empty())
		var plate_material = d.arch_driver.seats[0][1][0]
		assert(plate_material.get_shader_parameter("sf_arch_active"))
		assert(plate_material.shader.code.count("seat_arch(VERTEX,VERTEX_ID);")==1)
		d.cloth.hide()
		d._process(.03)
		assert(not sleeve.get_shader_parameter("sf_sleeve_on"))
		assert(not plate_material.get_shader_parameter("sf_arch_active"))
		d.cloth.show()
		d._process(.03)
		assert(sleeve.get_shader_parameter("sf_sleeve_on"))
		assert(plate_material.get_shader_parameter("sf_arch_active"))
		assert(plate_material.shader.code.count("seat_arch(VERTEX,VERTEX_ID);")==1)
	var dressed = vertices(d)
	room.Equip.show(room._worn[backing],false)
	d._process(.03)
	if sleeve: assert(not sleeve.get_shader_parameter("sf_sleeve_on"))
	var light = vertices(d)
	var waist = trousers.mesh.surface_get_arrays(0)[Mesh.ARRAY_VERTEX].duplicate() if trousers else null
	assert(light!=dressed)
	if shirt!="":
		room.Equip.show(room._worn[shirt],false)
		d._process(.03)
		var bare = vertices(d)
		print("MANTLE_BARE ",bare!=light)
		room.Equip.show(room._worn[shirt],true)
		d._process(.03)
		assert(vertices(d)==light)
		if trousers: assert(trousers.mesh.surface_get_arrays(0)[Mesh.ARRAY_VERTEX]==waist)
	room.Equip.show(room._worn[backing],true)
	d._process(.03)
	assert(vertices(d)==dressed)
	if sleeve: assert(d.sleeves.material.get_shader_parameter("sf_sleeve_on"))
	print("MANTLE_RESTORED ",backing)
	print("MANTLE_TEST_OK ",label)
	quit()

# //#GPT: Compare actual fitted positions, not resource IDs.
func vertices(d):
	return d.cloth.mesh.surface_get_arrays(d.surface)[Mesh.ARRAY_VERTEX].duplicate()
