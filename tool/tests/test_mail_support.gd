extends SceneTree
# Run in a prepared wardrobe with a mail cuirass and two thigh plates.
const Driver = preload("res://sf3d_joints.gd")

func _initialize():
	run.call_deferred()

# //#GPT: The driver must release both contacts when plates are removed, with no accumulation.
func run():
	var room = load("res://wardrobe.tscn").instantiate()
	root.add_child(room)
	await process_frame
	await process_frame
	var plate := []
	var drivers := []
	for group in room._worn.values():
		for mi in group:
			if mi.get_meta("sf3d_kind", "") == "cuisse": plate.append(mi)
			for child in mi.get_children():
				if child.get_script() == Driver and child.support != null:
					drivers.append(child)
	if plate.is_empty() or drivers.is_empty():
		push_error("Missing mail or thigh plates")
		quit(2)
		return
	for d in drivers:
		var mat = d.mail_materials[0]
		for i in 2:
			var key := "mail_start_"+str(i)
			var active = mat.get_shader_parameter(key)
			if not active is Vector4 or active.w <= 0.0:
				push_error("Plate has no support radius")
				quit(3)
				return
			room.Equip.show(plate,false)
			if mat.get_shader_parameter(key).w != 0.0:
				push_error("Hidden plate still pushes the hem")
				quit(4)
				return
			room.Equip.show(plate,true)
			if not is_equal_approx(mat.get_shader_parameter(key).w,active.w):
				push_error("Repeated fitting changed radius")
				quit(5)
				return
			print("MAIL_SUPPORT_OK ",i," ",active.w)
	quit(0)
