extends "res://sf3d_qa_probe.gd"

# //#GPT: Bind names, indexed hands, strap rotation and removal in isolation.
func _initialize():
	call_deferred("verify")

func verify():
	var sk := Skeleton3D.new()
	root.add_child(sk)
	for label in ["LeftArm","LeftForeArm","LeftHand","Hips"]:
		var id := sk.add_bone(label)
		sk.set_bone_rest(id,Transform3D(Basis.IDENTITY, Vector3.RIGHT*id))
	sk.reset_bone_poses()
	var guard := MeshInstance3D.new()
	sk.add_child(guard)
	guard.skeleton=NodePath("..")
	guard.skin=Skin.new()
	guard.skin.add_named_bind("Hips",Transform3D.IDENTITY)
	guard.skin.add_bind(2,Transform3D.IDENTITY)
	var a := []
	a.resize(Mesh.ARRAY_MAX)
	a[Mesh.ARRAY_VERTEX]=PackedVector3Array([Vector3(1.2,.1,0),Vector3(1.6,.1,.02),Vector3(1.6,.1,-.02)])
	a[Mesh.ARRAY_BONES]=PackedInt32Array([0,1,0,0,1,0,0,0,1,0,0,0])
	a[Mesh.ARRAY_WEIGHTS]=PackedFloat32Array([1,0,0,0,1,0,0,0,1,0,0,0])
	var m := ArrayMesh.new()
	m.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES,a)
	var mat := StandardMaterial3D.new()
	mat.resource_name="Guard_strap.001"
	m.surface_set_material(0,mat)
	guard.mesh=m
	var ids := arm_ids(guard,0,mat)
	assert(ids is ShaderMaterial)
	var mask: Image = ids.get_shader_parameter("qa_arm").get_image()
	assert(mask.get_pixel(0,0).r==0 and mask.get_pixel(1,0).r==1)
	guard.set_meta("sf3d_kind","bracer")
	guard.set_meta("sf3d_layer",3)
	var mail := MeshInstance3D.new()
	sk.add_child(mail)
	mail.set_meta("sf3d_layer",1)
	var sleeve = preload("res://sf3d_sleeve.gd").new()
	var shader := ShaderMaterial.new()
	shader.shader=Shader.new()
	shader.shader.code="shader_type spatial;\n"+sleeve.FOLD+"\nvoid vertex() {fold_cuff(VERTEX,VERTEX_ID); vec4 v = MODELVIEW_MATRIX * vec4(VERTEX,1.0);}"
	a[Mesh.ARRAY_VERTEX]=PackedVector3Array([Vector3(.7,.1,0),Vector3(-.2,.1,0),Vector3(.8,.1,.02)])
	mail.mesh=ArrayMesh.new()
	mail.mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES,a)
	mail.set_surface_override_material(0,shader)
	var node := {"rig":sk,"part":mail,"mail_materials":[shader]}
	sleeve.bind_guards(node,[guard])
	assert(sleeve.guards.size()==1)
	# //#GPT: Final rim displacement must be present in both display and triangle capture.
	var source := shader.shader.code
	assert(source.count("seat_mail_rim(VERTEX);")==1)
	assert(source.find("seat_mail_rim(VERTEX);")<source.find("vec4 v = MODELVIEW_MATRIX"))
	assert(source.find("seat_mail_rim(VERTEX);")>source.find("fold_cuff(VERTEX,"))
	var field: Image = shader.get_shader_parameter("sf_sleeve_mask").get_image()
	assert(field.get_pixel(0,0).r==1 and field.get_pixel(1,0).r==0)
	sk.set_bone_pose_rotation(1,Quaternion(Vector3.RIGHT,PI/2))
	sleeve.drive_guards(node,Transform3D.IDENTITY)
	var face: Vector4 = shader.get_shader_parameter("sf_strap_face")[0]
	assert(face.z>.99 and face.w>.1)
	guard.hide()
	sleeve.drive_guards(node,Transform3D.IDENTITY)
	assert(shader.get_shader_parameter("sf_strap_face")[0]==Vector4.ZERO)
	assert(shader.get_shader_parameter("sf_cuff_start")[0]==Vector4.ZERO)
	print("STRAP_TEST_OK")
	quit()
