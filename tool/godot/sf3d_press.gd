extends RefCounted

# //#GPT: Relax only indentation offsets. Keep authored detail and weld UV seams
# by bind position so copies of a vertex cannot diverge under overlapping guards.
static func relax(rest: PackedVector3Array, moved: PackedVector3Array, indices, gain: float, fade: Vector2, sleeved := false) -> void:
	var groups := {}
	var index := PackedInt32Array()
	var shift := PackedVector3Array()
	for i in rest.size():
		var key := Vector3i((rest[i]*100000.0).round())
		if not groups.has(key):
			groups[key]=groups.size()
			shift.append((moved[i]-rest[i])*gain)
		index.append(groups[key])
	var edge := PackedInt32Array()
	var degree := PackedInt32Array()
	degree.resize(shift.size())
	var count: int = indices.size() if indices!=null else rest.size()
	for i in count:
		var j := i-2 if i%3==2 else i+1
		var a := index[indices[i] if indices!=null else i]
		var b := index[indices[j] if indices!=null else j]
		edge.append(a)
		edge.append(b)
		degree[a]+=1
		degree[b]+=1
	for step in 4:
		var total := PackedVector3Array()
		total.resize(shift.size())
		for i in range(0,edge.size(),2):
			var a := edge[i]
			var b := edge[i+1]
			total[a]+=shift[b]
			total[b]+=shift[a]
		for i in shift.size():
			if degree[i]>0: shift[i]=shift[i].lerp(total[i]/degree[i],0.65)
	# Limit smoothing of trousers to the hip and upper thigh. Boots and
	# greaves have independent clearance and must keep their original fit.
	for i in rest.size():
		var mix := smoothstep(fade.x,fade.y,rest[i].y) if fade.y>fade.x else 1.0
		# //#GPT: Leave slack at the back of a drawn arm, tuck the front lip under the plate.
		var inward := shift[index[i]]
		if sleeved and fade.y>fade.x:
			inward *= 1.0 - 0.43*inward.normalized().z
		var target := rest[i]+inward
		moved[i]=target if mix==1.0 else moved[i].lerp(target,mix)

# //#GPT: Opposing mail offsets can turn a short armpit edge inside out.
# Smooth the combined skin displacement across connected triangles only.
static func smooth_pits(rest: PackedVector3Array, moved: PackedVector3Array, indices, pits: Array) -> void:
	var ids := PackedInt32Array()
	var blend := PackedFloat32Array()
	for i in rest.size():
		if rest[i]==moved[i]: continue
		var amount := 0.0
		for pit in pits:
			var r: float = pit[1]
			if r<=0.0: continue
			var d: float = rest[i].distance_squared_to(pit[0])/r
			amount=maxf(amount,1.0-smoothstep(0.35,1.0,d))
		if amount>0.0:
			ids.append(i)
			blend.append(amount)
	if ids.is_empty(): return
	var target := moved.duplicate()
	relax(rest,target,indices,1.0,Vector2.ZERO)
	for k in ids.size():
		var i := ids[k]
		moved[i]=moved[i].lerp(target[i],blend[k])


# //#GPT: Project only excess air onto the local skin normal. No tangential pull toward sparse samples.
static func thin_shift(p: Vector3, skin: Vector3, move: Vector3, reach: float) -> Vector3:
	var magnitude := move.length()
	if magnitude < reach*0.003: return Vector3.ZERO
	var inward := move/magnitude
	var separation := skin-p
	var gap := separation.dot(inward)
	var lateral := (separation-inward*gap).length()
	var blend := (1.0-smoothstep(reach*0.12,reach*0.35,lateral))*(1.0-smoothstep(reach*0.30,reach*0.55,gap))
	var excess := clampf(gap-reach*0.022,0.0,reach*0.14)
	return inward*excess*blend

# //#GPT: Feather the extra pressure into the edge without extending it onto exposed cloth.
static func apply_thin(base: PackedVector3Array, target: PackedVector3Array, indices) -> void:
	var smoothed := target.duplicate()
	relax(base,smoothed,indices,1.0,Vector2.ZERO)
	for i in base.size():
		var delta := target[i]-base[i]
		var distance := delta.length()
		if distance<0.000001: continue
		var share := clampf((smoothed[i]-base[i]).dot(delta)/(distance*distance),0.0,1.0)
		base[i]+=delta*(0.35+0.65*share)

# //#GPT: Use only maps for visible higher layers, resolving GLB names to the garment's own binds.
static func bindings(mi: MeshInstance3D, upper: Dictionary, own: float) -> Dictionary:
	if not mi.skin or not mi.has_meta("sf3d_src"): return {}
	var path := String(mi.get_meta("sf3d_src")).get_basename()+".cloth.json"
	if not mi.has_meta("sf3d_cloth_map"):
		var data = JSON.parse_string(FileAccess.get_file_as_string(path)) if FileAccess.file_exists(path) else null
		mi.set_meta("sf3d_cloth_map",data if data is Dictionary else {})
	var source: Dictionary = mi.get_meta("sf3d_cloth_map")
	if source.is_empty(): return {}
	var names := {}
	for i in mi.skin.get_bind_count():
		var name := String(mi.skin.get_bind_name(i))
		var bone := mi.skin.get_bind_bone(i)
		if name=="" and bone>=0 and mi.get_parent() is Skeleton3D and bone<mi.get_parent().get_bone_count():
			name=String(mi.get_parent().get_bone_name(bone))
		names[name]=i
	var lookup := []
	for name in source.names: lookup.append(names.get(String(name).replace(":","_"),-1))
	var result := {}
	for item in source.covers:
		if upper.get(item,-INF)<=own: continue
		for row in source.covers[item]:
			var key := Vector3i(row[0],row[1],row[2])
			# //#GPT: A sleeve cut can coexist with a bracer's weight transfer.
			if row[3]==0 and row[4]==1 and row[5].is_empty():
				if result.has(key): result[key][1]=1
				else: result[key]=[0,1,{}]
				continue
			if result.has(key) and result[key][0]>=row[3]: continue
			var mapped := {}
			for j in row[5].size():
				if row[6][j]<=0: continue
				var bind: int = lookup[int(row[5][j])]
				if bind<0:
					mapped.clear()
					break
				mapped[bind]=row[6][j]
			if not mapped.is_empty(): result[key]=[row[3],maxi(row[4],result[key][1] if result.has(key) else 0),mapped]
	return result

# //#GPT: Transfer normalized weights without changing UVs, morphs or the original garment.
static func follow_skin(arrays: Array, rules: Dictionary) -> Vector2i:
	if rules.is_empty() or arrays[Mesh.ARRAY_WEIGHTS]==null: return Vector2i.ZERO
	var points: PackedVector3Array = arrays[Mesh.ARRAY_VERTEX]
	var weights: PackedFloat32Array = arrays[Mesh.ARRAY_WEIGHTS]
	var bones: PackedInt32Array = arrays[Mesh.ARRAY_BONES]
	var stride: int = weights.size()/points.size()
	if stride not in [4,8] or bones.size()!=weights.size(): return Vector2i.ZERO
	var hidden := PackedByteArray()
	hidden.resize(points.size())
	var count := Vector2i.ZERO
	for i in points.size():
		var row = rules.get(Vector3i((points[i]*10000.0).round()))
		if row==null: continue
		if row[0]==0 and row[1]==1:
			hidden[i]=1
			continue
		var amount: float = row[0]
		var mix := {}
		for j in stride:
			var k := i*stride+j
			if weights[k]>0: mix[bones[k]]=float(mix.get(bones[k],0.0))+weights[k]*(1.0-amount)
		for bone in row[2]: mix[bone]=float(mix.get(bone,0.0))+amount*row[2][bone]
		var ids := mix.keys()
		ids.sort_custom(func(a,b): return mix[a]>mix[b])
		var total := 0.0
		for j in mini(stride,ids.size()): total+=mix[ids[j]]
		if total<=0.0: continue
		for j in stride:
			bones[i*stride+j]=ids[j] if j<ids.size() else 0
			weights[i*stride+j]=mix[ids[j]]/total if j<ids.size() else 0.0
		hidden[i]=int(row[1])
		count.x+=1
	arrays[Mesh.ARRAY_WEIGHTS]=weights
	arrays[Mesh.ARRAY_BONES]=bones
	var idx = arrays[Mesh.ARRAY_INDEX]
	if idx==null: idx=PackedInt32Array(range(points.size()))
	var keep := PackedInt32Array()
	for i in range(0,idx.size(),3):
		if hidden[idx[i]] and hidden[idx[i+1]] and hidden[idx[i+2]]:
			count.y+=1
		else:
			keep.append(idx[i]);keep.append(idx[i+1]);keep.append(idx[i+2])
	if count.y>0:
		arrays[Mesh.ARRAY_INDEX]=keep if not keep.is_empty() else PackedInt32Array([0,0,0])
	return count

# //#GPT: Close only covered seams. Keep the character mesh intact, including
# masks, welds and all vertices below the edge of a short sleeve.
static func seat_waist(sk: Skeleton3D, body: MeshInstance3D, rest: PackedVector3Array, moved: PackedVector3Array, bone: Callable) -> int:
	var hip: int = bone.call(sk,"hips")
	var left: int = bone.call(sk,"leftarm")
	var right: int = bone.call(sk,"rightarm")
	if mini(hip,mini(left,right))<0: return 0
	var center := sk.get_bone_global_rest(hip).origin
	var arms := [sk.get_bone_global_rest(left).origin,sk.get_bone_global_rest(right).origin]
	var span: float = arms[0].distance_to(arms[1])
	if span<1e-5: return 0
	if not sk.is_inside_tree() or not body.is_inside_tree(): return 0
	var tr := sk.global_transform.affine_inverse()*body.global_transform
	var inv := tr.basis.inverse()
	var count := 0
	for i in rest.size():
		var p := tr*rest[i]
		var q := (p-center)/span
		var delta := Vector3.ZERO
		if absf(q.y)<.26:
			var axis := Vector3(q.x,0,q.z)
			var r := axis.length()
			var band := 1.0-smoothstep(.04,.23,absf(q.y))
			var region := smoothstep(.08,.19,r)*(1.0-smoothstep(.54,.69,r))
			delta=-axis.normalized()*band*region*.046
		if delta.length_squared()<1e-10: continue
		var extra := inv*(delta*span)
		# Do not stack a full second press on deeply recessed vertices.
		var inward := maxf(0.0,(moved[i]-rest[i]).dot(extra.normalized()))
		var weight := 1.0-smoothstep(.035,.14,inward/span)
		moved[i]+=extra*weight
		count+=1
	return count
