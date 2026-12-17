extends RefCounted

# //#GPT: Relax only indentation offsets. Keep authored detail and weld UV seams
# by bind position so copies of a vertex cannot diverge under overlapping guards.
static func relax(rest: PackedVector3Array, moved: PackedVector3Array, indices, gain: float, fade: Vector2) -> void:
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
		var target := rest[i]+shift[index[i]]
		moved[i]=target if mix==1.0 else moved[i].lerp(target,mix)
