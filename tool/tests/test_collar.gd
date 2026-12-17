extends SceneTree

# //#GPT: The helmet can be toggled or removed at any frame without retaining old uniforms.
func _initialize():
	call_deferred("run")

func run():
	var rig := Skeleton3D.new()
	root.add_child(rig)
	rig.add_bone("Hips")
	rig.add_bone("Head")
	rig.set_bone_rest(1,Transform3D(Basis.IDENTITY,Vector3.UP))
	var hat := MeshInstance3D.new()
	hat.mesh=BoxMesh.new()
	hat.mesh.size=Vector3.ONE*.2
	hat.position=Vector3.UP
	hat.set_meta("sf3d_kind","helmet")
	rig.add_child(hat)
	var cap := MeshInstance3D.new()
	cap.mesh=BoxMesh.new()
	cap.set_meta("sf3d_kind","pauldron")
	rig.add_child(cap)
	var mat := ShaderMaterial.new()
	mat.shader=Shader.new()
	mat.shader.code="shader_type spatial; void vertex() { vec4 v = MODELVIEW_MATRIX * vec4(VERTEX,1.0); }"
	cap.set_surface_override_material(0,mat)
	var solver = load("res://sf3d_collar.gd")
	solver.attach(root,{"hat":[hat],"cap":[cap]},rig)
	var active = mat.get_shader_parameter("sf_helmet_size")
	assert(active.w>0.0)
	hat.hide()
	assert(mat.get_shader_parameter("sf_helmet_size")==Vector4.ZERO)
	hat.show()
	assert(mat.get_shader_parameter("sf_helmet_size")==active)
	print("HELMET_TOGGLE_OK")
	quit()
