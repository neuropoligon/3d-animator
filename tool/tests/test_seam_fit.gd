extends SceneTree
# //#GPT: The diagnostic must show the physical lining without replacing the
# original body triangles or leaving a patch after the shirt is removed.
func _initialize():
	call_deferred("verify")

func verify():
	var sk := Skeleton3D.new()
	root.add_child(sk)
	for name in ["hips","leftarm","rightarm"]:
		var id := sk.add_bone(name)
		var x := 0.0 if id==0 else (.5 if id==1 else -.5)
		sk.set_bone_rest(id,Transform3D(Basis.IDENTITY,Vector3(x,0 if id==0 else 1,0)))
	var skin := MeshInstance3D.new()
	var shirt := MeshInstance3D.new()
	sk.add_child(skin)
	sk.add_child(shirt)
	shirt.set_meta("sf3d_kind","undercloth")
	var m := ArrayMesh.new()
	var a := []
	a.resize(Mesh.ARRAY_MAX)
	a[Mesh.ARRAY_VERTEX]=PackedVector3Array([Vector3(.1,0,.2),Vector3(0,0,.2),Vector3(.1,.04,.2),Vector3(.48,.82,0),Vector3(.46,.79,0),Vector3(.49,.81,0)])
	a[Mesh.ARRAY_NORMAL]=PackedVector3Array([Vector3.BACK,Vector3.BACK,Vector3.BACK,Vector3.BACK,Vector3.BACK,Vector3.BACK])
	a[Mesh.ARRAY_INDEX]=PackedInt32Array([0,1,2,3,4,5])
	m.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES,a)
	shirt.mesh=m.duplicate()
	skin.mesh=m
	var line=preload("res://sf3d_lining.gd")
	var ids: PackedInt32Array = a[Mesh.ARRAY_INDEX].duplicate()
	var lookup := func(_rig,label): return sk.find_bone(label)
	var patch = line.back_seams(sk,skin,a[Mesh.ARRAY_VERTEX],ids,true,true,lookup)
	assert(patch.size()==6 and ids.is_empty())
	line.add_fabric(m,0,m.surface_get_arrays(0),patch,{},false)
	assert(m.get_surface_count()==2 and m.surface_get_name(1)=="SF3D_Lining")
	assert(m.surface_get_array_index_len(0)==6)
	shirt.hide()
	ids=a[Mesh.ARRAY_INDEX].duplicate()
	assert(line.back_seams(sk,skin,a[Mesh.ARRAY_VERTEX],ids,true,true,lookup).is_empty())
	assert(ids==a[Mesh.ARRAY_INDEX])
	print("SEAM_TEST_OK")
	quit()
