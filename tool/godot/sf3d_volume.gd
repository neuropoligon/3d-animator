extends Node
## Generate corrective morphs once in bind space. Runtime cost is one scalar per joint and target.
var sk: Skeleton3D
var joints := []
var targets := []
var height := 1.0
var right_axis := Vector3.RIGHT
var front := Vector3.BACK
var up := Vector3.UP
const SOFT := ["hauberk","undercloth","trousers","skirt","tunic","gambeson"]

@export var model_path: NodePath

# //#GPT: a generated scene supplies this path only on the installer, never on a driver.
func _ready() -> void:
	if not model_path.is_empty():
		var model := get_node_or_null(model_path)
		if model: install(model)

# //#GPT: accept both standard SF3D humanoid naming schemes.
func bone(key: String) -> int:
	for i in sk.get_bone_count():
		var label := String(sk.get_bone_name(i)).to_lower().replace(":","_").split("_")[-1] as String
		label = label.replace("upperleg","upleg").replace("lowerleg","leg").replace("upperarm","arm").replace("lowerarm","forearm")
		if label == key: return i
	return -1

# //#GPT: install before any mask can remove body triangles. Leave the imported resource intact.
static func install(character: Node, include_body := true) -> Node:
	var rig := character as Skeleton3D
	if not rig:
		var rigs := character.find_children("*","Skeleton3D",true,false)
		if rigs.is_empty(): return null
		rig = rigs[0]
	if rig.has_meta("sf3d_volume_driver"): return rig.get_meta("sf3d_volume_driver")
	var driver := new()
	driver.sk = rig
	if not driver.configure():
		driver.free()
		return null
	rig.add_child(driver)
	rig.set_meta("sf3d_volume_driver",driver)
	# //#GPT: A fitted pelvis needs no extra body morph. Mail still needs its own driver.
	if include_body:
		for mi in character.find_children("*","MeshInstance3D",true,false):
			if mi.skin and not mi.has_meta("sf3d_piece") and mi.get_node_or_null(mi.skeleton)==rig:
				driver.add_mesh(mi)
	rig.skeleton_updated.connect(driver.drive)
	driver.drive()
	return driver

# //#GPT: build axes from the character instead of assuming a fixed export rotation.
func configure() -> bool:
	var a := bone("leftupleg")
	var b := bone("rightupleg")
	var hips := bone("hips")
	var head := bone("head")
	if mini(mini(a,b),mini(hips,head)) < 0: return false
	var vertical := sk.get_bone_global_rest(head).origin-sk.get_bone_global_rest(hips).origin
	var foot := bone("leftfoot")
	height = vertical.length()*2.15
	if foot>=0:
		height = 1.10*absf((sk.get_bone_global_rest(head).origin-sk.get_bone_global_rest(foot).origin).dot(vertical.normalized()))
	if height < 0.001: return false
	up = vertical.normalized()
	right_axis = (sk.get_bone_global_rest(a).origin-sk.get_bone_global_rest(b).origin).normalized()
	front = right_axis.cross(up).normalized()
	if front.is_zero_approx(): return false
	up = front.cross(right_axis).normalized()
	for side in ["left","right"]:
		for spec in [["upleg","leg",0.145,0.047],["leg","foot",0.075,0.014],["forearm","hand",0.057,0.011],["arm","forearm",0.083,0.014]]:
			var id := bone(side+spec[0])
			var end := bone(side+spec[1])
			if id < 0 or end < 0: continue
			var parent := sk.get_bone_parent(id)
			if parent < 0: continue
			var rest := sk.get_bone_global_rest(id)
			var axis := rest.basis.inverse()*(sk.get_bone_global_rest(end).origin-rest.origin).normalized()
			if axis.is_zero_approx(): continue
			joints.append({"id":id,"parent":parent,"axis":axis,"centre":rest.origin,"kind":spec[0],
				"radius":height*spec[2],"max_d":height*spec[3],"key":"SF3D_Volume_"+side+spec[0],
				"base":sk.get_bone_rest(id).basis*axis})
			# //#GPT: Give each deltoid a separate channel for combined swing and twist.
			if spec[0]=="arm" and parent==bone(side+"shoulder"):
				var torso := sk.get_bone_parent(parent)
				if torso<0: continue
				var cap: Dictionary = joints.back().duplicate()
				cap.kind="deltoid"
				cap.key="SF3D_Volume_cap_"+side+"arm"
				cap.torso=torso
				cap.rest_up=sk.get_bone_global_rest(torso).basis.inverse()*up
				cap.rest_rot=sk.get_bone_rest(id).basis.orthonormalized().get_rotation_quaternion()
				cap.along=(rest.basis*axis).normalized()
				cap.radius=minf(height*.105,rest.origin.distance_to(sk.get_bone_global_rest(end).origin)*.66)
				joints.append(cap)
	return not joints.is_empty()

# //#GPT: derive the corrective delta from mixed weights. Protect the inside of folds.
func offset(j: Dictionary, p: Vector3, w: Dictionary, cloth: bool) -> Vector3:
	var d: Vector3 = p-j.centre
	var r := d.length()
	if r>=j.radius or r<height*0.006: return Vector3.ZERO
	var child := float(w.get(j.id,0.0))
	var parent := float(w.get(j.parent,0.0))
	var mix_weight := minf(1.0,4.0*parent*child)
	var fall := 1.0-smoothstep(0.65,1.0,r/j.radius)
	var dir := d/r
	# //#GPT: Fill the shoulder around the upper arm without lengthening the arm.
	if j.kind=="deltoid":
		if cloth: return Vector3.ZERO
		var along: Vector3 = j.along
		var radial := d.slide(along)
		var influence := smoothstep(.05,.70,parent+child)*smoothstep(.0,.32,child)
		var outer := smoothstep(-.8,.0,dir.dot(up))
		return radial.limit_length(j.radius*.58)*(.32*fall*outer*influence)
	if j.kind=="upleg":
		var rear := -d.dot(front)/height
		mix_weight = sqrt(mix_weight)
		if rear<=0.0: return Vector3.ZERO
		fall *= smoothstep(0.0,0.048,rear)*(1.0-smoothstep(0.035,0.067,absf(d.dot(right_axis))/height))
		fall *= 1.0-smoothstep(0.04,0.10,absf(d.dot(up))/height)
		if cloth: mix_weight = maxf(mix_weight, smoothstep(0.1,0.6,parent+child)*0.70)
	elif j.kind=="leg":
		fall *= smoothstep(-0.15,0.55,dir.dot(front))
	elif j.kind=="arm":
		fall *= smoothstep(-0.15,0.6,dir.dot(up))
	else:
		fall *= smoothstep(-0.25,0.45,-dir.dot(front))
	var strength := 0.61 if j.kind=="upleg" else 0.32
	return dir*minf(j.max_d,r*strength)*fall*mix_weight

# //#GPT: preserve face shapes, tangents, materials and eight-weight skinning.
func add_mesh(mi: MeshInstance3D, cloth := false) -> void:
	var src := mi.mesh as ArrayMesh
	if not src or not mi.skin or not src.get_surface_count(): return
	for j in joints:
		if mi.find_blend_shape_by_name(j.key)>=0: return
	var tr := sk.global_transform.affine_inverse()*mi.global_transform
	var inv := tr.basis.inverse()
	var binds := PackedInt32Array()
	for i in mi.skin.get_bind_count():
		var label := mi.skin.get_bind_name(i)
		binds.append(sk.find_bone(label) if label!="" else mi.skin.get_bind_bone(i))
	var used := {}
	var data := []
	for s in src.get_surface_count():
		var a := src.surface_get_arrays(s)
		var deltas := {}
		data.append([a,deltas])
		var mat := src.surface_get_material(s)
		if cloth:
			var tag := String(mat.resource_name).to_lower().split("_")[-1] as String if mat else ""
			if tag not in ["mail","cloth","fabric","leather","strap"] and (mi.get_meta("sf3d_kind","") not in SOFT or tag in ["plate","metal","steel","buckle"]): continue
		if a[Mesh.ARRAY_WEIGHTS]==null: continue
		var verts: PackedVector3Array = a[Mesh.ARRAY_VERTEX]
		var weights: PackedFloat32Array = a[Mesh.ARRAY_WEIGHTS]
		var slots: PackedInt32Array = a[Mesh.ARRAY_BONES]
		var stride := int(weights.size()/verts.size())
		for i in verts.size():
			var p := tr*verts[i]
			var w := {}
			for k in range(i*stride,(i+1)*stride):
				if weights[k]>0.0 and slots[k]<binds.size(): w[binds[slots[k]]]=weights[k]
			for j in joints:
				if not w.has(j.id) and not (cloth and j.kind=="upleg" and w.has(j.parent)): continue
				var delta := inv*offset(j,p,w,cloth)
				if delta.is_zero_approx(): continue
				if not deltas.has(j.key):
					var arr := PackedVector3Array()
					arr.resize(verts.size())
					deltas[j.key]=arr
					used[j.key]=true
				deltas[j.key][i]=delta
	if used.is_empty(): return
	var dst := ArrayMesh.new()
	dst.blend_shape_mode=src.blend_shape_mode
	var old := []
	for i in src.get_blend_shape_count():
		dst.add_blend_shape(src.get_blend_shape_name(i))
		old.append(mi.get_blend_shape_value(i))
	var active := joints.filter(func(j): return used.has(j.key))
	for j in active: dst.add_blend_shape(j.key)
	var absolute := dst.blend_shape_mode==Mesh.BLEND_SHAPE_MODE_NORMALIZED
	for s in data.size():
		var a: Array=data[s][0]
		var ds: Dictionary=data[s][1]
		var shapes := src.surface_get_blend_shape_arrays(s)
		for j in active:
			var shape := []
			shape.resize(Mesh.ARRAY_MAX)
			for k in [Mesh.ARRAY_VERTEX,Mesh.ARRAY_NORMAL,Mesh.ARRAY_TANGENT]:
				if a[k]==null: continue
				var arr = a[k].duplicate()
				if not absolute: arr.fill(0.0 if k==Mesh.ARRAY_TANGENT else Vector3.ZERO)
				if k==Mesh.ARRAY_VERTEX and ds.has(j.key):
					var delta: PackedVector3Array=ds[j.key]
					for i in arr.size(): arr[i]+=delta[i]
				shape[k]=arr
			shapes.append(shape)
		dst.add_surface_from_arrays(src.surface_get_primitive_type(s),a,shapes,{},src.surface_get_format(s)&Mesh.ARRAY_FLAG_USE_8_BONE_WEIGHTS)
		if dst.get_surface_count()!=s+1: return
		dst.surface_set_material(s,src.surface_get_material(s))
		dst.surface_set_name(s,src.surface_get_name(s))
	mi.mesh=dst
	for i in old.size(): mi.set_blend_shape_value(i,old[i])
	targets.append([mi,active])
	print("SF3D_VOLUME ",mi.name," ",active.size()," ",height)

# //#GPT: measure local swing, ignoring translation, parent motion and twist.
func drive() -> void:
	for j in joints:
		var axis: Vector3 = sk.get_bone_pose(j.id).basis*j.axis
		# //#GPT: Only recover volume on raised arms. Relative rotation includes axial twist.
		if j.kind=="deltoid":
			var rotation := sk.get_bone_pose(j.id).basis.orthonormalized().get_rotation_quaternion()
			var twist_swing := rad_to_deg(rotation.angle_to(j.rest_rot))
			var chest_up: Vector3 = sk.get_bone_global_pose(j.torso).basis*j.rest_up
			var reach: Vector3 = sk.get_bone_global_pose(j.id).basis*j.axis
			j.value = smoothstep(-.42,.34,reach.normalized().dot(chest_up.normalized()))*smoothstep(98.,124.,twist_swing)
			continue
		var bend := rad_to_deg(axis.angle_to(j.base))
		j.value = smoothstep(22.0,121.0,bend)
	for entry in targets:
		var mi: MeshInstance3D = entry[0]
		if not is_instance_valid(mi) or not mi.mesh: continue
		for j in entry[1]:
			var index := mi.find_blend_shape_by_name(j.key)
			if index>=0: mi.set_blend_shape_value(index,j.value)
