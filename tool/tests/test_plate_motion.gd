extends SceneTree
# Run in a fitted project with --lining. Check the real uniforms, including immediate seeks.
const Driver = preload("res://sf3d_head_clearance.gd")

func _initialize():
	run.call_deferred()

# //#GPT: Rotation must disappear with the support and return on the same paused pose.
func run():
	var room = load("res://wardrobe.tscn").instantiate()
	root.add_child(room)
	await process_frame
	await process_frame
	room._player.callback_mode_process = AnimationMixer.ANIMATION_CALLBACK_MODE_PROCESS_MANUAL
	var checked := 0
	for d in room.get_children():
		if d.get_script() != Driver or not is_instance_valid(d.chest): continue
		var tested := false
		for label in d.paired:
			var clip = d.paired[label]
			if not clip.has("hinges") or not room._player.has_animation(label): continue
			for i in clip.hinges.size():
				var h = clip.hinges[i]
				var side := 0
				if Vector3(h[0][3],h[0][4],h[0][5]).length() < 0.01: side = 1
				var v := Vector3(h[side][3],h[side][4],h[side][5])
				if v.length() < 0.01: continue
				room._player.play(label,0.0)
				room._player.seek(clip.start+float(i)/clip.fps,true)
				d._process(0.0)
				var found := false
				for pair in d.surfaces:
					if pair[1] != side: continue
					var mat = pair[0]
					var actual = mat.get_shader_parameter("sf_cap_turn")
					if not actual is Vector3 or actual.distance_to(v) > .0001:
						push_error("Missing or stale turn")
						quit(2)
						return
					d.chest.visible = false
					d._process(0.0)
					var off = mat.get_shader_parameter("sf_cap_turn")
					d.chest.visible = true
					d._process(0.0)
					if off != Vector3.ZERO or mat.get_shader_parameter("sf_cap_turn") != actual:
						quit(3)
						return
					found = true
				if not found:
					push_error("No plate material")
					quit(4)
					return
				print("PLATE_OK ",label," ",side," ",v)
				checked += 1
				tested = true
				break
			if tested: break
	quit(0 if checked else 5)
