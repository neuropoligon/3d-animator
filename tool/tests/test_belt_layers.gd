extends SceneTree
const E = preload("res://sf3d_equip.gd")

func _initialize():
	call_deferred("test")

# //#GPT: compare the belt vertices with the same item on both sides of the layer boundary.
func sample(belt):
	var points := PackedVector3Array()
	for mi in belt:
		for i in mi.mesh.get_surface_count():
			points.append_array(mi.mesh.surface_get_arrays(i)[Mesh.ARRAY_VERTEX])
	return points

func distance(a,b):
	var result := 0.0
	for i in a.size():
		result = maxf(result,a[i].distance_to(b[i]))
	return result

# //#GPT: Four or eight retained weights must still sum to one after each layer change.
func weight_error(belt) -> float:
	var worst := 0.0
	for mi in belt:
		for i in mi.mesh.get_surface_count():
			var arrays = mi.mesh.surface_get_arrays(i)
			var weights = arrays[Mesh.ARRAY_WEIGHTS]
			var count = arrays[Mesh.ARRAY_VERTEX].size()
			if weights == null or count == 0 or weights.size() not in [count*4, count*8]:
				return INF
			var stride: int = weights.size() / count
			for v in count:
				var total := 0.0
				for j in stride:
					var w: float = weights[v*stride+j]
					if not is_finite(w) or w < 0:
						return INF
					total += w
				worst = maxf(worst, absf(total-1.0))
	return worst

# //#GPT: Exercise a generated set as well as a fused belt, including its non-first surfaces.
func test():
	var room = load("res://wardrobe.tscn").instantiate()
	root.add_child(room)
	await process_frame
	var belt = room._worn[OS.get_environment("SF3D_TEST_BELT") if OS.has_environment("SF3D_TEST_BELT") else "belt_knight3"]
	var chest = room._worn[OS.get_environment("SF3D_TEST_CHEST") if OS.has_environment("SF3D_TEST_CHEST") else "cuirass_plate_mail"]
	# //#GPT: The default belt must match the explicit outer layer and survive repeated toggles.
	var automatic = belt[0].has_meta("sf3d_belt_layers")
	var auto_ok = true
	var equipped = sample(belt)
	if automatic:
		for cycle in 3:
			E.show(chest,false)
			auto_ok = auto_ok and is_equal_approx(E._cinch_level(belt[0]),2.9)
			auto_ok = auto_ok and distance(equipped,sample(belt)) > 1e-5
			E.show(chest,true)
			auto_ok = auto_ok and is_equal_approx(E._cinch_level(belt[0]),4.8)
			auto_ok = auto_ok and distance(equipped,sample(belt)) < 1e-6
		print("AUTO_BELT cycles=3 ok=",auto_ok)
	for mi in belt:
		if automatic:
			mi.remove_meta("sf3d_belt_layers")
		mi.set_meta("sf3d_layer0",2.9)
		mi.set_meta("sf3d_layer",2.9)
	E.show(chest,true)
	var initial = sample(belt)
	print("BELT initial ",initial.size()," ",belt[0].get_meta("sf3d_layer")," chest ",chest[0].get_meta("sf3d_layer"))
	E.show(chest,false)
	var bare = sample(belt)
	E.show(chest,true)
	var below = sample(belt)
	print("BELOW ",distance(bare,below)," repeat ",distance(initial,below)," layer ",belt[0].get_meta("sf3d_layer"))
	for mi in belt:
		mi.set_meta("sf3d_layer0",4.8)
		mi.set_meta("sf3d_layer",4.8)
	E.show(chest,false)
	var bare2 = sample(belt)
	E.show(chest,true)
	var above = sample(belt)
	if automatic:
		auto_ok = auto_ok and distance(equipped,above) < 1e-6
	var equipped_error := weight_error(belt)
	print("ABOVE ",distance(bare2,above)," layers ",distance(above,below))
	E.show(chest,false)
	var restored = sample(belt)
	var ok = auto_ok and initial.size() > 0 and distance(bare,below) < 1e-6 and distance(initial,below) < 1e-6
	ok = ok and distance(bare2,above) > 1e-5 and distance(bare2,restored) < 1e-6
	if belt[0].has_meta("sf3d_buckle"):
		var arc = belt[0].get_meta("sf3d_buckle")
		var mesh = belt[0].get_meta("sf3d_cinch_base")
		var base := PackedVector3Array()
		for sfc in mesh.get_surface_count():
			base.append_array(mesh.surface_get_arrays(sfc)[Mesh.ARRAY_VERTEX])
		var shifts := PackedVector3Array()
		for i in base.size():
			var p = base[i]
			var a = atan2(p.x-arc.cx,p.z-arc.cz)
			if absf(rad_to_deg(angle_difference(deg_to_rad(arc.angle),a))) <= arc.width/2:
				shifts.append(above[i]-bare2[i])
		var spread := 0.0
		for delta in shifts:
			spread = maxf(spread,delta.distance_to(shifts[0]))
		print("BUCKLE ",shifts.size()," spread ",spread," shift ",shifts[0])
		ok = ok and shifts.size()>10 and spread<1e-6 and shifts[0].length()>1e-6
	var bare_error := weight_error(belt)
	print("WEIGHT_ERROR ",equipped_error," bare ",bare_error)
	# Godot packs each weight into 16 bits.
	ok = ok and maxf(equipped_error,bare_error) <= 8.0/65535.0
	print("RESTORE ",distance(bare2,restored)," ok ",ok)
	quit(0 if ok else 1)
