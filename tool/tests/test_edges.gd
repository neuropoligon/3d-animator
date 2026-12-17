extends SceneTree

# //#GPT: The wrist adjustment needs an opposing cuff on the same side.
func _initialize():
	var rig := Skeleton3D.new()
	root.add_child(rig)
	rig.add_bone("leftforearm")
	rig.add_bone("lefthand")
	rig.set_bone_rest(0,Transform3D(Basis.IDENTITY,Vector3(1,0,0)))
	rig.set_bone_rest(1,Transform3D(Basis.IDENTITY,Vector3(2,0,0)))
	var arm := MeshInstance3D.new()
	arm.set_meta("sf3d_kind","bracer")
	rig.add_child(arm)
	var glove := MeshInstance3D.new()
	rig.add_child(glove)
	var box := BoxMesh.new()
	box.size=Vector3(0.35,0.2,0.2)
	glove.mesh=box
	glove.position=Vector3(1.95,0,0)
	var lookup := func(sk,name): return sk.find_bone(name)
	var edges = preload("sf3d_edges.gd")
	var field = edges.prepare(arm,rig,{"glove":[glove]},lookup)
	var ok := field!=null
	ok = ok and edges.prepare(arm,rig,{},lookup)==null
	for v in [Vector3(1.2,0.1,0),Vector3(-1.9,0.1,0)]:
		ok = ok and v.is_equal_approx(field.fit(v))
	var tip := Vector3(1.94,0.1,0)
	var q: Vector3 = field.fit(tip)
	ok = ok and q.x<tip.x and q.x>1.76 and q.y>0.08 and q.y<tip.y
	glove.position.x=-1.95
	ok = ok and edges.prepare(arm,rig,{"glove":[glove]},lookup)==null
	print("EDGES_TEST ",ok)
	quit(0 if ok else 1)
