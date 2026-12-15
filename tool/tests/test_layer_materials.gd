extends SceneTree
const J = preload("res://sf3d_joints.gd")

# //#GPT: exercise exported labels, keeping rigid pieces and opaque imports conservative.
func _initialize():
	for pair in [["trousers","trousers_wool_plate"], ["undercloth","undercloth_shirt_plate"],
			["cuirass","cuirass_plate_mail_strap"], ["cuirass","cuirass_plate_mail_mail"]]:
		if not J.soft(pair[0],pair[1]):
			push_error(str(pair))
			quit(1)
			return
	for pair in [["cuirass","cuirass_plate_mail_plate"], ["greave","greave_steel_plate"],
			["trousers","steel_plate"], ["pauldron","tripo_material"], ["undercloth","shirt_buckle"]]:
		if J.soft(pair[0],pair[1]):
			push_error(str(pair))
			quit(1)
			return
	print("MATERIALS_OK")
	quit()
