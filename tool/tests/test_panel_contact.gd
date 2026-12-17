extends SceneTree

const Contact = preload("res://sf3d_contact.gd")
const Track = preload("res://sf3d_head_clearance.gd")

# //#GPT: The same plate transform must reach the cloth on seek, reset and visibility changes.
func _init() -> void:
	call_deferred("run")

func run() -> void:
	assert(Contact.load_factor(Vector3.DOWN,false)==0.0)
	assert(Contact.load_factor(Vector3(-0.95,0.24,-0.19).normalized(),true)==0.0)
	assert(Contact.load_factor(Vector3(0,-0.5,0.86).normalized(),false)>0.99)
	assert(Contact.load_factor(Vector3(0,0,-1),false)==0.0)
	assert(Contact.load_factor(Vector3(0,0,1),false)==1.0)
	assert(Contact.load_factor(Vector3(0,0,1),true)==0.0)
	assert(Contact.load_factor(Vector3(-0.95,0.28,0.15).normalized(),true)>0.99)
	assert(Contact.load_factor(Vector3(0.95,0.28,0.15).normalized(),true)>0.99)
	var origins := PackedVector4Array([Vector4.ZERO,Vector4.ZERO])
	var ends := PackedVector4Array([Vector4(0,0,1,0),Vector4(0,0,1,0)])
	var raised := PackedVector4Array([Vector4(0,0,0,1),Vector4(0,0,0,1)])
	assert(Contact.shared_load(origins,ends,raised)==1.0)
	ends[1]=Vector4(0,-1,0,0)
	assert(Contact.shared_load(origins,ends,raised)==0.0)
	var frame := Transform3D(Basis(Vector3.UP,0.42),Vector3(1,2,3))
	var point := Vector3(1,0,0)
	var rot := Basis(Vector3.UP,0.3)
	var pivot := Vector3(0,0,2)
	var offset := Vector3(0.1,0,0)
	var motion := Transform3D(rot,pivot-rot*pivot+offset)
	var expected := frame*(pivot+rot*(point-pivot)+offset)
	assert(Contact.plate_point(frame*point,frame,motion).is_equal_approx(expected))
	var driver := Track.new()
	var plate := MeshInstance3D.new()
	var player := AnimationPlayer.new()
	var library := AnimationLibrary.new()
	library.add_animation("Test",Animation.new())
	player.add_animation_library("",library)
	player.play("Test")
	driver.player=player
	driver.panels.append([plate,1])
	driver.clips={"Test":{"start":0.0,"fps":30,"offsets":[[[0,0,0],[0.1,0,0]]],
		"hinges":[[[0,0,0,0,0,0],[0,0,2,0,0.3,0]]]}}
	driver._process(0.0)
	assert(plate.get_meta("sf3d_panel_pose").is_equal_approx(motion))
	driver.clips.clear()
	driver._process(0.0)
	assert(plate.get_meta("sf3d_panel_pose")==Transform3D.IDENTITY)
	# Hidden guards must clear the uniforms without a second animation tick.
	var sk := Skeleton3D.new()
	root.add_child(sk)
	for bone in ["hip","leg","knee"]:
		sk.add_bone(bone)
	sk.set_bone_rest(2,Transform3D(Basis.IDENTITY,Vector3.BACK))
	sk.set_bone_pose_position(2,Vector3(0,0,1))
	sk.force_update_all_bone_transforms()
	var mat := ShaderMaterial.new()
	mat.shader=Shader.new()
	mat.shader.code="shader_type spatial;"+Contact.PATCH+"void vertex(){seat_cloth(VERTEX,1.0);}"
	var contact := Contact.new()
	contact.spans.append([1,2,0.1,[[plate,0.1,0.8]],false,0,true])
	var node = {"rig":sk,"surfaces":[mat],"part":plate}
	plate.remove_meta("sf3d_panel_pose")
	contact.drive(node,Transform3D.IDENTITY,1.0)
	assert(mat.get_shader_parameter("sleeve_start")[0].w>0)
	# //#GPT: The contact rings must read the mesh and track the actual skin binds.
	var body := MeshInstance3D.new()
	body.skin=Skin.new()
	body.skin.add_named_bind("leg",Transform3D.IDENTITY)
	body.skin.add_named_bind("hip",Transform3D.IDENTITY)
	var arr := []
	arr.resize(Mesh.ARRAY_MAX)
	arr[Mesh.ARRAY_VERTEX]=PackedVector3Array([Vector3(0.1,0,0.2),Vector3(0,0.1,0.4),Vector3(-0.1,0,0.6)])
	arr[Mesh.ARRAY_BONES]=PackedInt32Array([0,1,0,0,0,1,0,0,0,1,0,0])
	arr[Mesh.ARRAY_WEIGHTS]=PackedFloat32Array([0.75,0.25,0,0,1,0,0,0,1,0,0,0])
	var mesh := ArrayMesh.new()
	mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES,arr)
	body.mesh=mesh
	contact.skin_body=body
	contact.drive(node,Transform3D.IDENTITY,1.0)
	assert(absf(mat.get_shader_parameter("sf_skin_section")[3].x-0.1)<0.001)
	sk.set_bone_pose_position(0,Vector3(0.04,0,0))
	sk.force_update_all_bone_transforms()
	contact.drive(node,Transform3D.IDENTITY,1.0)
	assert(absf(mat.get_shader_parameter("sf_skin_section")[3].x-0.11)<0.001)
	body.free()
	plate.visible=false
	contact.drive(node,Transform3D.IDENTITY,1.0)
	assert(mat.get_shader_parameter("sleeve_start")[0]==Vector4.ZERO)
	assert(mat.get_shader_parameter("sleeve_delta")[0]==Vector4.ZERO)
	sk.free()
	plate.free()
	driver.free()
	player.free()
	print("PANEL_CONTACT_OK")
	quit()
