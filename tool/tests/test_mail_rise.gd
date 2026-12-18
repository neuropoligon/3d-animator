extends SceneTree
# Run in a wardrobe with a matched trouser and mail clearance profile.
const Driver = preload("res://sf3d_joints.gd")

func _initialize():
	run.call_deferred()

# //#GPT: Swapping a mail shirt must release the trouser rise even on a paused pose.
func run():
	var room = load("res://wardrobe.tscn").instantiate()
	root.add_child(room)
	await process_frame
	await process_frame
	var checked := 0
	for group in room._worn.values():
		for mi in group:
			if mi.get_meta("sf3d_kind", "") != "trousers": continue
			for driver in mi.get_children():
				if driver.get_script() != Driver or driver.mail_layers.is_empty(): continue
				for active in [true, false, true]:
					room.Equip.show(driver.mail_layers, active)
					for mat in driver.surfaces:
						if mat.get_shader_parameter("sf_under_mail") != active:
							push_error("Stale mail pressure on trousers")
							quit(3)
							return
						if active:
							var radii = mat.get_shader_parameter("sf_rise_radius")
							if not radii is PackedVector4Array or radii.size()!=80 or radii.count(Vector4.ZERO)==80:
								push_error("Missing posed skin profile")
								quit(4)
								return
						checked += 1
	if checked == 0:
		push_error("Missing trouser and mail profile")
		quit(2)
		return
	print("MAIL_RISE_OK ", checked)
	quit(0)
