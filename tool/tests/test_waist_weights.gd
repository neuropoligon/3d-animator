extends SceneTree
## Copy beside the exported scripts and run godot --headless --script res://test_waist_weights.gd

# //#GPT: UV twins on the raised waistband should move together without
# changing the atlas or transferring weights to a leg below the blend zone.
func _initialize():
	var rig := Skeleton3D.new()
	var pants := MeshInstance3D.new()
	pants.skin=Skin.new()
	for name in ["Hips","Spine","LeftUpLeg","RightUpLeg"]:
		pants.skin.add_bind(rig.add_bone(name),Transform3D.IDENTITY)
	var a := []
	a.resize(Mesh.ARRAY_MAX)
	var uv := PackedVector2Array([Vector2.ZERO,Vector2.ONE,Vector2(.5,.2)])
	a[Mesh.ARRAY_TEX_UV]=uv.duplicate()
	a[Mesh.ARRAY_BONES]=PackedInt32Array([0,1,2,3,0,1,2,3,0,1,2,3])
	a[Mesh.ARRAY_WEIGHTS]=PackedFloat32Array([1,0,0,0,0,0,1,0,0,0,0,1])
	var v := PackedVector3Array([Vector3.ZERO,Vector3.ZERO,Vector3.DOWN])
	preload("res://sf3d_waist_overlap.gd").waist_weights(rig,pants,a,v,Vector3.ZERO,1.0)
	var w: PackedFloat32Array = a[Mesh.ARRAY_WEIGHTS]
	assert(a[Mesh.ARRAY_TEX_UV]==uv)
	assert(absf(w[0]-w[4])<.1 and w[11]==1.0)
	for i in 3:
		var total := 0.0
		for j in 4: total+=w[i*4+j]
		assert(is_equal_approx(total,1.0))
	pants.free()
	rig.free()
	print("WAIST_TEST_OK")
	quit()
