extends SceneTree
## Run with --headless --path <lab> --fixed-fps 60 --script <absolute path to this file>.
const Actor = preload("res://character.gd")
var sample: Array[Vector3] = []
var count := 0

func _initialize() -> void:
	call_deferred("_test")

# //#GPT: sample after all modifiers rather than reading the restored mixer pose.
func _test() -> void:
	var actor := Actor.new()
	root.add_child(actor)
	assert(actor.configure("goblin"))
	assert(actor.evolution != null)
	# //#GPT: equipped items share the skin palette, and visibility must round-trip independently.
	if actor.config.has("wardrobe"):
		assert(actor.equipment.size()==actor.config.wardrobe.size())
	for key in actor.equipment:
		var item: MeshInstance3D = actor.equipment[key]
		assert(item.skin == actor._skin_blend._skin)
		actor.equip(key,false)
		var worn := JSON.stringify(actor.settings())
		actor.equip(key,true)
		assert(actor.restore(JSON.parse_string(worn)))
		for other in actor.equipment:
			assert(actor.equipment[other].visible == (other!=key))
		# //#GPT: undo the underlayer adjustment unless another piece still covers it.
		if not actor.config.has("wardrobe"):
			actor.equip(key,true)
			continue
		var patch=actor.model.find_child("covered_by_"+key,true,false)
		if patch:
			assert(patch.visible and patch.skin==actor._skin_blend._skin)
		var shape := "lining_"+str(actor.config.wardrobe[key].region)
		var covered := false
		for other in actor.equipment:
			if actor.equipment[other].visible and actor.config.wardrobe[other].region==actor.config.wardrobe[key].region:
				covered=true
		for mesh_part in actor.meshes:
			var lining := mesh_part.find_blend_shape_by_name(shape)
			if lining>=0:
				assert(mesh_part.get_blend_shape_value(lining)==float(covered))
		actor.equip(key,true)
		if patch:
			assert(not patch.visible)
		for mesh_part in actor.meshes:
			var lining := mesh_part.find_blend_shape_by_name(shape)
			if lining>=0:
				assert(mesh_part.get_blend_shape_value(lining)==1.0)
	var sk := actor.skeleton
	var mesh := actor.meshes[0]
	var ids := PackedInt32Array()
	for key in ["Hips","Head","LeftHand","RightHand","LeftFoot","RightFoot"]:
		ids.append(sk.find_bone("mixamorig_"+key))
	sk.skeleton_updated.connect(func():
		sample.clear()
		for i in ids:
			sample.append(sk.get_bone_global_pose(i).origin*actor.model.scale.x)
	)
	var worst := 0.0
	for build in [[0,0,0],[100,0,0],[0,100,0],[0,0,100],[100,0,100],[0,100,100]]:
		actor.apply({"height":300,"arms":11,"legs":-8,"shoulders":9,"neckLength":6,
			"hands":14,"feet":8,"head":-6,"pelvis":10,"chest":7,"neckWidth":12,
			"lean":build[0],"full":build[1],"muscle":build[2]})
		var expected := actor.values.duplicate()
		expected.erase("evolution")
		for clip in ["Walk","Run","Punch","Squat"]:
			actor.play(clip)
			actor.player.speed_scale=0
			for step in range(11):
				var t := step*.1
				actor.apply({"evolution":step*10})
				var saved := actor.values.duplicate()
				for item in actor.equipment.values():
					var target: int = item.find_blend_shape_by_name("goblin")
					assert(target>=0 and absf(item.get_blend_shape_value(target)-(1-actor.evolution.blend))<.0001)
				assert(actor.player.current_animation==clip)
				assert(absf(mesh.get_blend_shape_value(mesh.find_blend_shape_by_name("goblin")) - (1-actor.evolution.blend))<.0001)
				var start: Array
				for f in range(9):
					actor.player.seek((f/9.0)*actor.player.current_animation_length,true)
					await process_frame
					await process_frame
					assert(sample.size()==ids.size())
					for v in sample:
						assert(v.is_finite() and v.length()<5.0)
					if clip=="Squat":
						if f==0:
							start=sample.duplicate()
						for j in [4,5]:
							var offset: Vector3=sample[j]-start[j]
							worst=maxf(worst,Vector2(offset.x,offset.z).length())
					count+=1
				assert(actor.values==saved)
				saved.erase("evolution")
				assert(saved==expected)
		print("build ",build," poses ",count," squat max mm ",worst*1000)
	assert(worst<.001)
	actor.player.speed_scale=1
	actor.play("Run")
	actor.evolve_to(0,.35)
	await actor._transition.finished
	assert(actor.values.evolution==0)
	actor.evolve_to(100,.65)
	for i in 12:
		await process_frame
	assert(actor.evolving() and actor.values.evolution>0 and actor.values.evolution<100)
	var snapshot := JSON.stringify(actor.settings())
	await actor._transition.finished
	assert(actor.values.evolution==100 and actor.player.current_animation=="Run")
	assert(actor.restore(JSON.parse_string(snapshot)))
	assert(actor.values.evolution>0 and actor.values.evolution<100)
	print("JSON and playback OK ",count)
	quit()
