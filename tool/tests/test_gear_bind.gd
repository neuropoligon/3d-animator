extends SceneTree
# Run in a generated wardrobe with --headless --path <wardrobe> --script <this-file>.
const E = preload("res://sf3d_equip.gd")

# //#GPT: the garment must be stationary at rest, including missing and index-based binds.
func _initialize() -> void:
	var source := Skeleton3D.new()
	var dest := Skeleton3D.new()
	for rig in [source, dest]:
		rig.add_bone("Hips")
		rig.add_bone("Leg")
		rig.set_bone_parent(1, 0)
		rig.set_bone_rest(1, Transform3D(Basis.IDENTITY, Vector3.DOWN * 0.3))
	source.add_bone("Old")
	source.set_bone_parent(2, 1)
	dest.set_bone_rest(0, Transform3D(Basis(Vector3.RIGHT, 0.15), Vector3.UP * 0.07))
	var piece := MeshInstance3D.new()
	var shared := Skin.new()
	var offset := Transform3D(Basis.IDENTITY, Vector3.RIGHT * 0.02)
	shared.add_named_bind("Leg", source.get_bone_global_rest(1).affine_inverse() * offset)
	shared.add_bind(0, offset)
	shared.add_named_bind("Old", shared.get_bind_pose(0))
	piece.skin = shared
	E._rebind(piece, source, dest)
	var ok := piece.skin != shared and shared.get_bind_name(2) == &"Old"
	for i in 3:
		var b := dest.find_bone(piece.skin.get_bind_name(i))
		ok = ok and b >= 0 and (dest.get_bone_global_rest(b) * piece.skin.get_bind_pose(i)).is_equal_approx(offset)
	piece.skin = shared
	E._rebind(piece, source, source)
	ok = ok and piece.skin.get_bind_pose(0).is_equal_approx(shared.get_bind_pose(0))
	piece.free()
	source.free()
	dest.free()
	print("GEAR_BIND_OK ", ok)
	quit(0 if ok else 1)
