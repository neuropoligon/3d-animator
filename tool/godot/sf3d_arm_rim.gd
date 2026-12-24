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

# //#GPT: Rounded, tapered guard in units of the measured forearm shell.
# Resolve near the closest end and along the wall in a single smooth pass.
const MAIL_RIM = """
void seat_mail_rim(inout vec3 p){
	for(int k=0;k<2;k++){
		vec4 a=sf_cuff_start[k];
		if(a.w<=0.0) continue;
		vec3 line=sf_cuff_end[k].xyz-a.xyz;
		float h=length(line)/a.w;
		if(h<0.01) continue;
		vec3 axis=line/(h*a.w);
		vec3 offset=(p-a.xyz)/a.w;
		float z=dot(offset,axis);
		vec3 radial=offset-z*axis;
		float radius=length(radial);
		float end_gap=max(-z,z-h);
		if(end_gap>=.38 || radius>=1.26 || radius<.001) continue;
		float wall=radius-mix(1.14,.93,clamp(z/h,0.0,1.0));
		float side=smoothstep(-.4,.4,wall-end_gap);
		float gap=mix(end_gap,wall,side);
		vec3 push=mix(z<h*.5 ? -axis : axis,radial/radius,side);
		// Avoid pulling distant layers across the axis of a folded arm.
		float depth=clamp(.10-gap,0.0,.30)*smoothstep(.20,.60,radius);
		p+=push*(a.w*depth);
	}
}
"""

# //#GPT: The forearm can pass the ribs. Restrict its support plane to
# the corresponding sleeve by projecting rest vertices onto the upper arm.
static func bind_sleeve_mask(node,guards: Array) -> void:
	if guards.is_empty() or not node.part.mesh: return
	var rig: Skeleton3D = node.rig
	for s in node.part.mesh.get_surface_count():
		var sm = node.part.get_surface_override_material(s)
		if not sm in node.mail_materials: continue
		var hook := "vec4 v = MODELVIEW_MATRIX * vec4(VERTEX"
		if sm.shader.code.contains(hook) and not sm.shader.code.contains("void seat_mail_rim("):
			var sh := Shader.new()
			sh.code=sm.shader.code.replace("void vertex() {",MAIL_RIM+"void vertex() {").replace(hook,"seat_mail_rim(VERTEX);\n"+hook)
			sm.shader=sh
		var v: PackedVector3Array = preload("sf3d_equip.gd")._relative(rig,node.part)*node.part.mesh.surface_get_arrays(s)[Mesh.ARRAY_VERTEX]
		var img := Image.create_empty(256,ceili(v.size()/256.0),false,Image.FORMAT_RG8)
		for g in guards:
			var origin := rig.get_bone_global_rest(g[1]).origin
			var axis := rig.get_bone_global_rest(g[2]).origin-origin
			if axis.length_squared()<1e-9: continue
			for i in v.size():
				var offset := v[i]-origin
				var t := axis.dot(offset)/axis.length_squared()
				if t<.15 or t>1.45: continue
				var dist := (offset-t*axis).length()/axis.length()
				var w := smoothstep(.15,.43,t)*(1.0-smoothstep(.48,.75,dist))
				if w>0.0:
					img.set_pixel(i%256,i>>8,Color(w,0,0) if g[11]==0 else Color(0,w,0))
		sm.set_shader_parameter("sf_sleeve_mask",ImageTexture.create_from_image(img))

# //#GPT: enable the automatic limit only where a rigid cuirass covers the clavicle.
static func joint_limit(sk: Skeleton3D, meshes: Array, find: Callable) -> Dictionary:
	var pairs := []
	for side in ["left","right"]:
		var ids := PackedInt32Array()
		for suffix in ["shoulder","arm","forearm","hand"]:
			ids.append(find.call(sk,side+suffix))
		if ids.has(-1):continue
		var valid := true
		for i in range(1,4):
			if sk.get_bone_parent(ids[i])!=ids[i-1]:valid=false
		if not valid:continue
		var start := sk.get_bone_global_rest(ids[0]).origin
		var end := sk.get_bone_global_rest(ids[1]).origin
		var span := start.distance_to(end)
		if span<0.0001:continue
		var covered := false
		for mi in meshes:
			if mi.mesh==null or mi.skin==null:continue
			for surface in mi.mesh.get_surface_count():
				var arrays:Array=mi.mesh.surface_get_arrays(surface)
				if arrays[Mesh.ARRAY_BONES]==null or arrays[Mesh.ARRAY_WEIGHTS]==null:continue
				var verts:PackedVector3Array=arrays[Mesh.ARRAY_VERTEX]
				var bones:PackedInt32Array=arrays[Mesh.ARRAY_BONES]
				var weights:PackedFloat32Array=arrays[Mesh.ARRAY_WEIGHTS]
				var stride:=int(bones.size()/maxi(1,verts.size()))
				var binds:={}
				for j in mi.skin.get_bind_count():
					var nm:String=mi.skin.get_bind_name(j)
					binds[j]=sk.find_bone(nm) if nm!="" else mi.skin.get_bind_bone(j)
				var rigid:=0
				var flexible:=0
				for j in verts.size():
					var pos:Vector3=mi.transform*verts[j]
					if pos.distance_squared_to(end)>span*span*.42:continue
					var arm_weight:=0.0
					var collar_weight:=0.0
					for k in stride:
						var idx:=j*stride+k
						var bone:int=binds.get(bones[idx],-1)
						if bone==ids[1]:arm_weight+=weights[idx]
						if bone==ids[0]:collar_weight+=weights[idx]
					if arm_weight>.2:flexible+=1
					elif collar_weight>.1:rigid+=1
				if rigid>=4 and rigid>flexible*2:covered=true
		if covered:
			pairs.append([str(sk.get_bone_name(ids[0])),str(sk.get_bone_name(ids[1])),ids[2],ids[3]])
	if pairs.is_empty():return {}
	return {"pairs":pairs,"from":38.0,"max":62.0,"preserve_grip":true}


# //#GPT: slide the arm pivot clear of the rim, compensating at elbow and wrist.
static func pose_arm(sk: Skeleton3D, pair: Array, amount: float) -> void:
	var s:int=pair[0]
	var u:int=pair[1]
	var e:int=pair[2]
	var w:int=pair[3]
	var parent:=sk.get_bone_parent(s)
	if parent<0:return
	# The two-link reach calculation assumes a rigid chain.
	for bone in pair:
		if not sk.get_bone_pose_scale(bone).is_equal_approx(Vector3.ONE):return
	var a:=sk.get_bone_global_pose(s)
	var b:=sk.get_bone_global_pose(u)
	var c:=sk.get_bone_global_pose(e)
	var d:=sk.get_bone_global_pose(w)
	var upper:=b.origin.distance_to(c.origin)
	var lower:=c.origin.distance_to(d.origin)
	var orig:=b.origin.distance_to(d.origin)
	if minf(upper,lower)<.0001 or orig<.0001:return
	var chest:=sk.get_bone_global_rest(parent)
	var anchor:=sk.get_bone_global_rest(s).origin
	var arm:=sk.get_bone_global_rest(u).origin
	# Keep the slide lateral to the chest, even on rigs with swept-back clavicles.
	var side:=Vector3.RIGHT*signf(arm.x-anchor.x)
	if side.length_squared()<.9:return
	var torso:=sk.get_bone_global_pose(parent).basis*chest.basis.inverse()
	var offset:=torso*(side+Vector3.UP*.5+Vector3.BACK*.25)*anchor.distance_to(arm)*.15*amount
	var reach:=maxf(orig,(upper+lower)*.996)
	var strength:=1.0
	var lo:=0.0
	var hi:=1.0
	for i in 12:
		var distance:=(b.origin+offset*strength).distance_to(d.origin)
		if distance<=reach and distance>=absf(upper-lower)+.0001:
			lo=strength
			if i==0:break
		else:hi=strength
		strength=(lo+hi)*.5
	if lo<.001:return
	var chord:=(d.origin-b.origin).normalized()
	var pole:=(c.origin-b.origin).slide(chord)
	var start:=b.origin+offset*lo*smoothstep(.01,.12,pole.length()/upper)
	if start.is_equal_approx(b.origin):return
	var axis:=(d.origin-start).normalized()
	pole=pole.slide(axis)
	if pole.length()<upper*.005:return
	var length:=start.distance_to(d.origin)
	if length<=absf(upper-lower) or length>=upper+lower:return
	var along:=(upper*upper-lower*lower+length*length)/(2*length)
	var elbow:=start+axis*along+pole.normalized()*sqrt(maxf(0,upper*upper-along*along))
	var qa:=Quaternion((c.origin-b.origin).normalized(),(elbow-start).normalized())*b.basis.get_rotation_quaternion()
	var qb:=Quaternion((d.origin-c.origin).normalized(),(d.origin-elbow).normalized())*c.basis.get_rotation_quaternion()
	sk.set_bone_pose_position(u,a.affine_inverse()*start)
	sk.set_bone_pose_rotation(u,(a.basis.get_rotation_quaternion().inverse()*qa).normalized())
	sk.set_bone_pose_rotation(e,(qa.inverse()*qb).normalized())
	sk.set_bone_pose_rotation(w,(qb.inverse()*d.basis.get_rotation_quaternion()).normalized())

# //#GPT: preserve the original textured sleeve under an open rigid armhole.
# Both the cuirass and the pad can remove the same triangles. Filter each
# contributor before merging the masks, in the body's rest coordinate system.
static func armhole_zones(sk: Skeleton3D, local: Transform3D, find: Callable) -> Array:
	var zones := []
	for side in ["left","right"]:
		var arm: int = find.call(sk,side+"arm")
		var elbow: int = find.call(sk,side+"forearm")
		if arm < 0 or elbow < 0 or sk.get_bone_parent(elbow) != arm:
			continue
		var root := local * sk.get_bone_global_rest(arm).origin
		var end := local * sk.get_bone_global_rest(elbow).origin
		var length := root.distance_to(end)
		if length > .0001:
			zones.append([root,root.lerp(end,.45),pow(.91*length,2)])
	return zones


# //#GPT: keep the saved mask immutable when switching outfits.
static func protect_armholes(cut: Dictionary, zones: Array) -> Dictionary:
	if zones.is_empty() or cut.is_empty():
		return cut
	var result := cut.duplicate()
	for key in cut:
		var p := Vector3(key)*.001
		for zone in zones:
			var closest := Geometry3D.get_closest_point_to_segment(p,zone[0],zone[1])
			if p.distance_squared_to(closest) < zone[2]:
				result.erase(key)
				break
	return result
