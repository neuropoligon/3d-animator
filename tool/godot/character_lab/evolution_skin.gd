extends SkeletonModifier3D
## Eight influences per vertex, split evenly between orc and goblin.
## Each half uses its own set of bind matrices on the SAME animated joints.
var fraction := .5
var _skin: Skin
var _bones := PackedInt32Array()
var _rest: Array[Transform3D] = []

# //#GPT: redirect the second four indices once, on a private GPU mesh.
func prepare(body:MeshInstance3D, sk:Skeleton3D) -> void:
	_skin = body.skin.duplicate()
	body.skin = _skin
	var count := _skin.get_bind_count()
	_skin.set_bind_count(count*2)
	for i in count:
		var id := _skin.get_bind_bone(i)
		if id < 0:
			id = sk.find_bone(_skin.get_bind_name(i))
		_bones.append(id)
		_skin.set_bind_bone(count+i,id)
	attach(body)

# //#GPT: reuse the same pair of joint palettes for independently visible wearable surfaces.
func attach(body: MeshInstance3D) -> void:
	var mesh: ArrayMesh = body.mesh.duplicate()
	body.mesh = mesh
	body.skin = _skin
	var count := _bones.size()
	for part in mesh.get_surface_count():
		var arrays := mesh.surface_get_arrays(part)
		var total: int = arrays[Mesh.ARRAY_VERTEX].size()
		var joints: PackedInt32Array = arrays[Mesh.ARRAY_BONES]
		var weights: PackedFloat32Array = arrays[Mesh.ARRAY_WEIGHTS]
		if weights.size()!=total*8 or RenderingServer.mesh_surface_get_format_skin_stride(mesh.surface_get_format(part),total)!=32:
			push_error("Expected paired skin influences")
			return
		var bytes := PackedByteArray()
		bytes.resize(total*32)
		for i in total:
			for k in 8:
				var at := i*32+k*2
				bytes.encode_u16(at,joints[i*8+k]+(count if k>=4 else 0))
				bytes.encode_u16(at+16,roundi(weights[i*8+k]*65535.0))
		mesh.surface_update_skin_region(part,0,bytes)

func update_rest(sk: Skeleton3D, t:float) -> void:
	fraction=t
	_rest.clear()
	for i in _bones:
		_rest.append(sk.get_bone_global_rest(i).affine_inverse())

# //#GPT: scale the full posed affine transform, including translation, in bone space.
# The two factors sum to two because each set is stored with half the original weight.
func _process_modification_with_delta(_delta:float) -> void:
	var sk := get_skeleton()
	var n := _rest.size()
	for i in n:
		var local_zero := sk.get_bone_global_pose(_bones[i]).affine_inverse().origin
		var base := _rest[i]
		var a := 2.0*fraction
		var b := 2.0-a
		_skin.set_bind_pose(i,Transform3D(base.basis*a,local_zero.lerp(base.origin,a)))
		_skin.set_bind_pose(i+n,Transform3D(base.basis*b,local_zero.lerp(base.origin,b)))
