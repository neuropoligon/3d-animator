extends SceneTree
## Generated wardrobe for hero_goblin_undercloth, with short boots, tall boots and both shin plates.
const Knee=preload("res://sf3d_knee.gd")

func _initialize():
	call_deferred("test")

# //#GPT: Exercise all three rim profiles on the same live driver, including hidden alternatives.
func test():
	var room=load("res://wardrobe.tscn").instantiate()
	room.pieces=[] as Array[PackedScene]
	for item in ["cuisse","boot","boot_2","boot_3","greave","character_hero_14","hero_armor_10","character_hero_16"]:
		room.pieces.append(load("res://wear_"+item+".glb"))
	root.add_child(room)
	for i in 4:await process_frame
	var drivers=room.get_children().filter(func(n):return n.get_script()==Knee)
	if drivers.size()!=2:quit(1);return
	var pl=room._player
	pl.speed_scale=0.
	pl.play("SitIdle",0.)
	pl.seek(1.52,true)
	for i in 3:await process_frame
	for driver in drivers:
		if driver.lowers.size()!=3:quit(2);return
		if driver.pair[1].get_meta("sf3d_kind")!="greave":quit(3);return
	for selected in ["boot_2","character_hero_14","greave","boot_2","boot","boot_3","hero_armor_10","character_hero_16"]:
		for item in room._worn:
			if item!="cuisse":room.Equip.show(room._worn[item],item==selected)
		for f in 2:await process_frame
		var supported=selected in ["boot_2","character_hero_14","greave"]
		for d in drivers:
			if supported and not room._worn[selected].has(d.pair[1]):quit(4);return
			if supported and (d.seam>0.)!=(selected=="character_hero_14"):quit(5);return
			for entry in d.materials:
				var active=supported and (entry[1]==0 or entry[2]==d.pair[1])
				var gain=entry[0].get_shader_parameter("sf_knee_gain")
				if not is_finite(gain) or absf(gain-float(active))>.001:quit(6);return
			d.pair[0].visible=false
			for entry in d.materials:
				if entry[0].get_shader_parameter("sf_knee_gain")!=0.:quit(7);return
			d.pair[0].visible=true
		print("SWITCH ",selected," ",supported)
	pl.stop()
	drivers[0].rig.reset_bone_poses()
	drivers[0].rig.force_update_all_bone_transforms()
	for d in drivers:
		for option in d.lowers:
			for other in d.lowers:other[0].visible=other==option
			d.update()
			for entry in d.materials:
				if entry[0].get_shader_parameter("sf_knee_gain")>.00001:quit(8);return
	print("KNEE_VARIANTS_OK")
	quit()
