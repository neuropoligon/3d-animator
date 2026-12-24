extends SceneTree

# //#GPT: The contact field follows plate tilt including frames with no
# authored clearance, and must reset when the user changes equipment.
func _initialize():
	call_deferred("verify")

func verify():
	var track = preload("res://sf3d_head_clearance.gd").new()
	var player := AnimationPlayer.new()
	var lib := AnimationLibrary.new()
	lib.add_animation("aim",Animation.new())
	lib.add_animation("release",Animation.new())
	player.add_animation_library("",lib)
	root.add_child(player)
	var piece := MeshInstance3D.new()
	root.add_child(piece)
	track.player=player
	track.panels=[[piece,0]]
	track.clips={"aim":{"start":0.0,"fps":30,"offsets":[[[.01,0,0],[0,0,0]]],
		"hinges":[[[0,0,0,0,0,PI/2],[0,0,0,0,0,0]]]}}
	player.play("aim")
	track._process(0.0)
	var tr: Transform3D=piece.get_meta("sf3d_panel_pose")
	assert((tr*Vector3.RIGHT).is_equal_approx(Vector3(.01,1,0)))
	player.play("release")
	track._process(0.0)
	assert(piece.get_meta("sf3d_panel_pose")==Transform3D.IDENTITY)
	var seat=preload("res://sf3d_head_clearance.gd").ArchSeat.new()
	var points:=PackedVector3Array()
	for i in 30:
		points.append(Vector3(.41,.01,.01*i))
	var texture=seat.lookup(PackedVector3Array([points[6],points[6],Vector3(.32,.15,0)]),points,.07,Vector3.ZERO,1.0)
	var field: Image=texture.get_image()
	var total := 0.0
	for i in 6:
		assert(field.get_pixel(0,i)==field.get_pixel(1,i))
		for k in 4:
			var id: float= field.get_pixel(0,i)[k]
			var pinned: float= field.get_pixel(2,i)[k]
			assert(is_finite(id) and id>=0 and id<31)
			assert(pinned==floorf(pinned))
			total+=2.0*(id-floorf(id))
	assert(absf(total-1.0)<.0001)
	track.free()
	print("ARCH_TEST_OK")
	quit()
