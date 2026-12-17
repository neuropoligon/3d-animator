extends SceneTree

# //#GPT: The active plate is required, and UV duplicates share a bind position.
func _init() -> void:
	var press=preload("../godot/sf3d_press.gd")
	var mi := MeshInstance3D.new()
	mi.skin=Skin.new()
	mi.skin.add_named_bind("Other",Transform3D.IDENTITY)
	mi.skin.add_named_bind("mixamorig_Arm",Transform3D.IDENTITY)
	mi.set_meta("sf3d_src","res://wear_shirt.glb")
	var coverage := []
	for p in [Vector3i.ZERO,Vector3i(10000,0,0),Vector3i(0,10000,0)]:
		coverage.append([p.x,p.y,p.z,1.0,1,[0],[1.0]])
	mi.set_meta("sf3d_cloth_map",{"names":["mixamorig:Arm"],"covers":{"plate":coverage}})
	assert(press.bindings(mi,{},0.5).is_empty())
	assert(press.bindings(mi,{"plate":0.1},0.5).is_empty())
	var rules=press.bindings(mi,{"plate":3.0},0.5)
	var original := []
	original.resize(Mesh.ARRAY_MAX)
	original[Mesh.ARRAY_VERTEX]=PackedVector3Array([Vector3.ZERO,Vector3.RIGHT,Vector3.UP,Vector3.ONE,Vector3.ZERO])
	original[Mesh.ARRAY_INDEX]=PackedInt32Array([0,1,2,4,2,3])
	var bones := PackedInt32Array()
	var weights := PackedFloat32Array()
	for i in 5:
		bones.append_array(PackedInt32Array([0,0,0,0]))
		weights.append_array(PackedFloat32Array([1,0,0,0]))
	original[Mesh.ARRAY_BONES]=bones
	original[Mesh.ARRAY_WEIGHTS]=weights
	var arrays := original.duplicate(true)
	assert(press.follow_skin(arrays,rules)==Vector2i(4,1))
	assert(arrays[Mesh.ARRAY_INDEX]==PackedInt32Array([4,2,3]))
	assert(arrays[Mesh.ARRAY_BONES][0]==1 and arrays[Mesh.ARRAY_BONES][16]==1)
	assert(arrays[Mesh.ARRAY_BONES][12]==0)
	assert(press.follow_skin(original,press.bindings(mi,{},0.5))==Vector2i.ZERO)
	assert(original[Mesh.ARRAY_INDEX].size()==6 and original[Mesh.ARRAY_BONES][0]==0)
	# //#GPT: Hiding a covered triangle does not rewrite the shirt weights.
	var cuts := []
	for row in coverage:
		cuts.append([row[0], row[1], row[2], 0, 1, [], []])
	mi.set_meta("sf3d_cloth_map",{"names":["mixamorig:Arm"],"covers":{"mail":cuts}})
	var masked := original.duplicate(true)
	var hide = press.bindings(mi,{"mail":2.4},0.5)
	assert(press.follow_skin(masked,hide)==Vector2i(0,1))
	assert(masked[Mesh.ARRAY_INDEX]==PackedInt32Array([4,2,3]))
	assert(masked[Mesh.ARRAY_WEIGHTS]==original[Mesh.ARRAY_WEIGHTS])
	assert(masked[Mesh.ARRAY_BONES]==original[Mesh.ARRAY_BONES])
	assert(press.bindings(mi,{},0.5).is_empty())
	for row in coverage: row[4]=0
	for both in [{"plate":coverage,"mail":cuts},{"mail":cuts,"plate":coverage}]:
		mi.set_meta("sf3d_cloth_map",{"names":["mixamorig:Arm"],"covers":both})
		var joint = press.bindings(mi,{"plate":3.0,"mail":2.4},0.5)
		assert(press.follow_skin(original.duplicate(true),joint)==Vector2i(4,1))
	mi.free()
	print("CLOTH_BIND_OK")
	quit()
