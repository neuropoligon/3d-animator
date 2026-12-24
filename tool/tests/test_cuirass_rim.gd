extends SceneTree
const Waist = preload("res://sf3d_waist_overlap.gd")

# //#GPT: compare the full ring to short, open, and already weighted armour.
func shell(height: float, sectors: int, fitted: bool) -> MeshInstance3D:
	var mi := MeshInstance3D.new()
	mi.skin=Skin.new()
	for i in 3:mi.skin.add_bind(i,Transform3D.IDENTITY)
	var verts := PackedVector3Array()
	var joints := PackedInt32Array()
	var weights := PackedFloat32Array()
	for i in sectors:
		var p := Vector3(sin(TAU*i/48.),0,cos(TAU*i/48.))
		var q := Vector3(sin(TAU*(i+1)/48.),0,cos(TAU*(i+1)/48.))
		for v in [p+Vector3.UP*height,q+Vector3.UP*height,p+Vector3.UP*3.]:
			verts.append(v)
			joints.append_array(PackedInt32Array([1,2,0,0]))
			weights.append_array(PackedFloat32Array([.5,.25,.25,0] if fitted else [.5,.5,0,0]))
	var a := []
	a.resize(Mesh.ARRAY_MAX)
	a[Mesh.ARRAY_VERTEX]=verts
	a[Mesh.ARRAY_BONES]=joints
	a[Mesh.ARRAY_WEIGHTS]=weights
	mi.mesh=ArrayMesh.new()
	mi.mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES,a)
	var mat=ShaderMaterial.new()
	mat.shader=Shader.new()
	mat.shader.code="shader_type spatial; void vertex() { }"
	mi.set_surface_override_material(0,mat)
	return mi

# //#GPT: keep the original mesh immutable and avoid applying the same transfer twice.
func _initialize():
	var rig := Skeleton3D.new()
	for name in ["Hips","Spine","Spine1"]:
		var id=rig.add_bone(name)
		if id>0:
			rig.set_bone_parent(id,id-1)
			rig.set_bone_rest(id,Transform3D(Basis.IDENTITY,Vector3.UP))
	for mi in [shell(.8,48,false),shell(0.,15,false),shell(0.,48,true)]:
		var original=mi.mesh
		Waist.seat_cuirass(rig,[mi])
		assert(mi.mesh==original)
		assert(not mi.get_surface_override_material(0).shader.code.contains("sf_rim_rest"))
		mi.set_surface_override_material(0,null)
		mi.free()
	var plate=shell(0.,48,false)
	var src=plate.mesh
	Waist.seat_cuirass(rig,[plate])
	var mat=plate.get_surface_override_material(0)
	var shader=mat.shader
	assert(plate.mesh==src and shader.code.contains("sf_rim_rest"))
	var img=mat.get_shader_parameter("sf_rim_rest").get_image()
	assert(img.get_pixel(0,0).a>.75 and img.get_pixel(2,0).a==0.)
	assert(src.surface_get_arrays(0)[Mesh.ARRAY_WEIGHTS][2]==0.)
	var bent=Transform3D(Basis(Vector3.RIGHT,deg_to_rad(87)),Vector3.ZERO)
	assert(Waist.bend_gain(bent,bent)==0.)
	var partial=Transform3D(Basis(Vector3.RIGHT,deg_to_rad(57)),Vector3.ZERO)
	assert(is_equal_approx(Waist.bend_gain(Transform3D.IDENTITY,partial),.5))
	assert(is_equal_approx(Waist.bend_gain(bent,bent*partial),.5))
	assert(Waist.bend_gain(Transform3D.IDENTITY,bent)==1.)
	assert(Waist.bend_gain(bent,Transform3D.IDENTITY)==0.)
	Waist.seat_cuirass(rig,[plate])
	assert(mat.shader==shader)
	plate.set_surface_override_material(0,null)
	plate.free()
	rig.free()
	print("CUIRASS_RIM_OK")
	quit()
