extends SceneTree

# //#GPT: UV duplicates must share a displacement, lower edges must retain the boot fit.
func _initialize():
	var rest := PackedVector3Array([Vector3.UP,Vector3.ONE,Vector3.ZERO,Vector3.UP,Vector3.ZERO,Vector3.LEFT])
	var moved := rest.duplicate()
	moved[0]+=Vector3.RIGHT
	moved[2]+=Vector3.DOWN
	var stored := moved[2]
	preload("sf3d_press.gd").relax(rest,moved,null,0.45,Vector2(0.1,0.9))
	var ok := moved[0]==moved[3] and moved[2]==stored and rest[0]==Vector3.UP
	ok = ok and moved[0].x>0 and moved[0].x<0.45 and moved[0].is_finite()
	# //#GPT: Pressed armpit vertices share motion, untouched skin and distant joints stay fixed.
	var points := PackedVector3Array([Vector3.ZERO,Vector3.RIGHT*.02,Vector3.UP*.02,
			Vector3.LEFT, Vector3.FORWARD, Vector3.DOWN])
	var deformed := points.duplicate()
	deformed[0]+=Vector3.RIGHT*.01
	deformed[1]-=Vector3.RIGHT*.01
	deformed[3]+=Vector3.UP*.04
	var outside := deformed[3]
	preload("sf3d_press.gd").smooth_pits(points,deformed,null,[[Vector3.ZERO,.01]])
	ok = ok and deformed[0].distance_to(deformed[1])>.015
	ok = ok and deformed[2]==points[2] and deformed[3]==outside
	print("PRESS_TEST ",ok)
	quit(0 if ok else 1)
