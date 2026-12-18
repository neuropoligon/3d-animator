extends SceneTree

# //#GPT: Weld UV copies without bridging the gap between separate sheets.
func _initialize():
	var solver = preload("res://sf3d_mantle_grid.gd")
	var v := PackedVector3Array([Vector3(.4,0,0),Vector3(.42,0,0),Vector3(.4,0,.03),
		Vector3(.4,0,0),Vector3(.38,0,0),Vector3(.4,0,-.03),
		Vector3(.4,.001,0),Vector3(.42,.001,0),Vector3(.4,.001,.03),
		Vector3(0,.5,0),Vector3(.01,.5,0),Vector3(0,.5,.01)])
	for stride in [4,8]:
		var a := []
		a.resize(Mesh.ARRAY_MAX)
		var bones := PackedInt32Array()
		var weights := PackedFloat32Array()
		var ids := PackedInt32Array()
		for i in v.size():
			ids.append(i)
			for k in stride:
				bones.append((0 if i==0 else (1 if i<6 else 2)) if k==0 else 0)
				weights.append(1.0 if k==0 else 0.0)
		a[Mesh.ARRAY_INDEX]=ids
		a[Mesh.ARRAY_BONES]=bones
		a[Mesh.ARRAY_WEIGHTS]=weights
		assert(solver.relax_mail(a,v,Vector3.ZERO,1.0,false)==9)
		var values := []
		for i in v.size():
			var row := Vector3.ZERO
			for k in stride:
				var j: int = i*stride+k
				row[a[Mesh.ARRAY_BONES][j]]+=a[Mesh.ARRAY_WEIGHTS][j]
			assert(is_equal_approx(row.x+row.y+row.z,1.0))
			values.append(row)
		assert(values[0].is_equal_approx(values[3]) and values[0].y>0)
		assert(values[6]==Vector3.BACK and values[9]==Vector3.BACK)
		assert(values[2].z==0.0)
	# //#GPT: A fifth influence survives the blend and the untouched hood keeps its bind.
	var mixed := []
	mixed.resize(Mesh.ARRAY_MAX)
	mixed[Mesh.ARRAY_VERTEX]=v.slice(0,6)
	mixed[Mesh.ARRAY_INDEX]=PackedInt32Array([0,1,2])
	mixed[Mesh.ARRAY_BONES]=PackedInt32Array([0,1,2,3,1,2,3,4,0,1,3,4,0,1,2,3,6,0,0,0,7,0,0,0])
	var equal := PackedFloat32Array()
	equal.resize(24)
	equal.fill(.25)
	mixed[Mesh.ARRAY_WEIGHTS]=equal
	assert(solver.relax_mail(mixed,mixed[Mesh.ARRAY_VERTEX],Vector3.ZERO,1.0,true)>0)
	assert(mixed[Mesh.ARRAY_WEIGHTS].size()==48)
	assert(mixed[Mesh.ARRAY_WEIGHTS][4]>0)
	assert(mixed[Mesh.ARRAY_BONES][40]==7 and mixed[Mesh.ARRAY_WEIGHTS][40]==.25)
	print("MAIL_GRID_OK")
	quit()
