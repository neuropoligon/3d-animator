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
	print("PRESS_TEST ",ok)
	quit(0 if ok else 1)
