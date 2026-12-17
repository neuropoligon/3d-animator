extends RefCounted

# //#GPT: The open end of a shoulder shell must not sever or collapse the upper arm.
static func relief(rig: Skeleton3D, press: Dictionary, find: Callable, body_space: Transform3D) -> Dictionary:
	var moves := press.duplicate()
	for side in ["left","right"]:
		var joint: int = find.call(rig,side+"arm")
		var elbow: int = find.call(rig,side+"forearm")
		if joint<0 or elbow<0: continue
		var start := body_space*rig.get_bone_global_rest(joint).origin
		var axis := body_space*rig.get_bone_global_rest(elbow).origin-start
		var length := axis.length()
		if length<0.0001: continue
		for key in press:
			var t := (Vector3(key)*0.001-start).dot(axis)/axis.length_squared()
			if t<=0.10 or t>0.85: continue
			var w := smoothstep(0.10,0.34,t)
			var delta: Vector3 = press[key]
			moves[key]=delta.lerp(Vector3.ZERO,w)
	return moves
