extends SceneTree

# //#GPT: Run with Godot --headless --path tool --script res://tests/test_thin_press.gd.
func _init() -> void:
	var press=preload("../godot/sf3d_press.gd")
	var reach := 0.04
	var shift: Vector3 = press.thin_shift(Vector3(0,0.005,0), Vector3.ZERO,Vector3.DOWN*0.003,reach)
	assert(is_equal_approx(shift.y, -0.00412))
	assert(shift.x==0 and shift.z==0)
	for p in [Vector3.UP*0.0007,Vector3.DOWN*0.002,Vector3(0.02,0.005,0),Vector3.UP*0.03]:
		assert(press.thin_shift(p,Vector3.ZERO,Vector3.DOWN*0.003,reach)==Vector3.ZERO)
	var base := PackedVector3Array([Vector3.ZERO,Vector3.RIGHT,Vector3.FORWARD])
	var target := base.duplicate()
	target[0]+=shift
	press.apply_thin(base,target,null)
	assert(base[0].y<0 and base[0].y>=shift.y)
	assert(base[1]==Vector3.RIGHT and base[2]==Vector3.FORWARD)
	print("THIN_PRESS_OK")
	quit()
