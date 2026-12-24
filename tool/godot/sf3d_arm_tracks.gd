extends RefCounted
## Layer live helmet clearance over the selected chest tracks without editing imported animations.
var pairs := []
var player: AnimationPlayer

# //#GPT: check visible helmets independently of the optional baked chest tracks.
func install(pl: AnimationPlayer, worn: Dictionary) -> void:
	HelmetArms.attach(worn)
	var path := "res://arm_fit.json"
	if not FileAccess.file_exists(path):
		return
	var data = JSON.parse_string(FileAccess.get_file_as_string(path))
	if not data is Dictionary or data.get("version") != 1 or not worn.has(data.get("item","")) or worn[data.item].is_empty():
		return
	player = pl
	var local := {}
	for label in pl.get_animation_list():
		var name := String(label).get_file()
		if not data.clips.has(name):
			continue
		var src := pl.get_animation(label)
		var clip = data.clips[name]
		var ids := {}
		for i in src.get_track_count():
			if src.track_get_type(i) == Animation.TYPE_ROTATION_3D:
				var bone := src.track_get_path(i).get_concatenated_subnames()
				for joint in clip.tracks:
					if String(joint).replace(":", "_") == bone or joint == bone:
						ids[i] = joint
		if ids.size() != clip.tracks.size():
			continue
		var fixed := src.duplicate() as Animation
		for i in ids:
			var keys = clip.tracks[ids[i]]
			if fixed.track_is_compressed(i):
				ids = {}
				break
			for k in range(fixed.track_get_key_count(i)-1,-1,-1):
				fixed.track_remove_key(i,k)
			for k in keys.size():
				var q = keys[k]
				var time: float = clip.start + float(k)/clip.fps
				var delta := Quaternion(q[0],q[1],q[2],q[3]).normalized()
				fixed.rotation_track_insert_key(i,time,(delta * src.rotation_track_interpolate(i,time)).normalized())
		if ids.is_empty():
			continue
		var live := src.duplicate() as Animation
		var library := pl.find_animation_library(src)
		if not local.has(library):
			var copy := pl.get_animation_library(library).duplicate() as AnimationLibrary
			pl.remove_animation_library(library)
			pl.add_animation_library(library, copy)
			local[library] = true
		var lib := pl.get_animation_library(library)
		lib.remove_animation(name)
		lib.add_animation(name,live)
		pairs.append([live,src,fixed,ids.keys()])
	var item = worn[data.item][0]
	item.visibility_changed.connect(_switch.bind(item))
	_switch(item)

# //#GPT: restore original tracks without restarting the current clip when the cuirass is removed.
func _switch(item: MeshInstance3D) -> void:
	if not is_instance_valid(player) or not item.is_inside_tree():
		return
	for pair in pairs:
		var live: Animation = pair[0]
		var source: Animation = pair[2] if item.visible else pair[1]
		for i in pair[3]:
			live.remove_track(i)
			source.copy_track(i,live)
			live.track_move_to(live.get_track_count()-1,i)
	if player.current_animation != "":
		player.seek(player.current_animation_position,true)

# //#GPT: Use the visible fitted helmet even when there are no baked chest tracks.
class HelmetArms extends SkeletonModifier3D:
	const E = preload("sf3d_equip.gd")
	var head := -1
	var neck := -1
	var shells := []
	var chains := []

	# //#GPT: Cache a sparse surface in head space. A hollow visor or horns need not fill a box.
	static func attach(worn: Dictionary) -> void:
		var sk: Skeleton3D
		var helmets := []
		for group in worn.values():
			for mi in group:
				if not mi.mesh or mi.get_meta("sf3d_kind","")!="helmet": continue
				var rig := mi.get_node_or_null(mi.skeleton) as Skeleton3D
				if not rig or (sk and sk!=rig): continue
				sk=rig
				helmets.append(mi)
		if not sk or sk.has_node("SF3DHelmetArms"): return
		var node := HelmetArms.new()
		node.name="SF3DHelmetArms"
		node.neck=E._bone_named(sk,"neck")
		node.head=E._bone_named(sk,"head")
		if node.head<0:
			node.free()
			return
		var span := INF
		for side in ["left","right"]:
			var ids := []
			for part in ["shoulder","arm","forearm","hand"]:
				var id := E._bone_named(sk,side+part)
				if id<0 or (not ids.is_empty() and sk.get_bone_parent(id)!=ids.back()): break
				ids.append(id)
			if ids.size()!=4 or sk.get_bone_parent(ids[0])<0: continue
			var length := sk.get_bone_rest(ids[2]).origin.length()
			if length<.0001: continue
			span=minf(span,length)
			node.chains.append([ids,1.0 if side=="left" else -1.0])
		if node.chains.is_empty():
			node.free()
			return
		for mi in helmets:
			var bins := {}
			var tr := E._relative(sk,mi)
			for i in mi.mesh.get_surface_count():
				for p in mi.mesh.surface_get_arrays(i)[Mesh.ARRAY_VERTEX]:
					var v: Vector3=tr*p
					var k := Vector3i((v/(span*.12)).round())
					if not bins.has(k) or absf(v.x)>absf(bins[k].x): bins[k]=v
			node.shells.append([mi,PackedVector3Array(bins.values()),tr*mi.mesh.get_aabb()])
		sk.add_child(node)
		sk.move_child(node,1 if sk.has_node("SF3DShoulderCap") else 0)

	# //#GPT: Resolve the arm first, then test the preserved grip against the helmet.
	func _process_modification() -> void:
		var sk := get_skeleton()
		if not sk:return
		var local := sk.get_bone_global_rest(head)*sk.get_bone_global_pose(head).affine_inverse()
		for chain in chains:
			clear_arm(sk,local,chain[0],chain[1])
		clear_wrists(sk,local)

	# //#GPT: Ease the crown away from overhead wrists without moving either hand.
	func clear_wrists(sk: Skeleton3D,local: Transform3D) -> void:
		if neck<0 or sk.get_bone_parent(head)!=neck:return
		var parent := sk.get_bone_parent(neck)
		if parent<0:return
		var pivot := local*sk.get_bone_global_pose(neck).origin
		var centre := sk.get_bone_global_rest(head).origin
		var correction := Vector3.ZERO
		for chain in chains:
			var ids: Array=chain[0]
			var wrist := local*sk.get_bone_global_pose(ids[3]).origin
			var span := sk.get_bone_rest(ids[2]).origin.length()
			var high := smoothstep(.12,.55,(wrist.y-centre.y)/span)
			if high<=0.:continue
			var radius := span*.38
			var gap := radius*radius
			var sum := Vector3.ZERO
			for shell in shells:
				if not is_instance_valid(shell[0]) or not shell[0].is_visible_in_tree():continue
				if not shell[2].grow(radius).has_point(wrist):continue
				for point in shell[1]:
					var diff: Vector3=point-wrist
					var d := diff.length_squared()
					if d>=radius*radius:continue
					var w := 1.-d/(radius*radius)
					sum+=diff*w*w
					gap=minf(gap,d)
			var axis := (wrist-pivot).cross(sum)
			if axis.length_squared()<1e-14:continue
			correction+=axis.normalized()*high*(1.-smoothstep(.15,.38,sqrt(gap)/span))
		var strength := correction.length()
		if strength<.001:return
		var frame := local.basis*sk.get_bone_global_pose(parent).basis
		var axis := (frame.inverse()*correction).normalized()
		var turn := Quaternion(axis,deg_to_rad(3.)*minf(1.,strength))
		sk.set_bone_pose_rotation(neck,(turn*sk.get_bone_pose_rotation(neck)).normalized())


	# //#GPT: Slide the clavicle root and rotate the bent elbow around the wrist axis.
	func clear_arm(sk: Skeleton3D,local: Transform3D,ids: Array,side: float) -> void:
		var s: int=ids[0]
		var parent := sk.get_bone_parent(s)
		var chest := sk.get_bone_global_pose(parent)
		var torso := chest.basis*sk.get_bone_global_rest(parent).basis.inverse()
		var up := torso.y.normalized()
		var out := torso.x.normalized()*side
		var a := sk.get_bone_global_pose(ids[1])
		var b := sk.get_bone_global_pose(ids[2])
		var c := sk.get_bone_global_pose(ids[3])
		var arm := b.origin-a.origin
		var lift := smoothstep(-.16,.38,arm.normalized().dot(up))
		if lift<=0:return
		var length := arm.length()
		var lower := b.origin.distance_to(c.origin)
		if minf(length,lower)<.0001 or a.origin.distance_squared_to(c.origin)<length*length*1e-6:return
		for id in ids:
			if not sk.get_bone_pose_scale(id).is_equal_approx(Vector3.ONE):return
		var start := local*a.origin
		var end := local*b.origin
		var r := length*.405
		var gap := r*r
		var radius := r+length*.5
		for shell in shells:
			if not is_instance_valid(shell[0]) or not shell[0].is_visible_in_tree():continue
			if not shell[2].grow(radius).has_point((start+end)*.5):continue
			for p in shell[1]:
				var near := Geometry3D.get_closest_point_to_segment(p,start,end)
				gap=minf(gap,near.distance_squared_to(p))
		if gap>=r*r:return
		var bend := arm.slide((c.origin-a.origin).normalized()).length()/length
		var push := minf(.343,(r-sqrt(gap))/length)*lift*smoothstep(.012,.08,bend)
		var offset := (out+up*.35+torso.z.normalized()*.58)*length*push
		var limit := maxf(a.origin.distance_to(c.origin),(length+lower)*.996)
		var lo := 0.0
		var hi := 1.0
		for i in 12:
			var f := (lo+hi)*.5
			if (a.origin+offset*f).distance_to(c.origin)>limit: hi=f
			else: lo=f
		offset*=lo
		if offset.length_squared()<length*length*1e-8:return
		var start_arm := a.origin+offset
		var axis := c.origin-start_arm
		var d := axis.length()
		if d<=absf(length-lower)+.001*length or d>=length+lower:return
		axis/=d
		var pole := arm.slide(axis)
		if pole.length()<length*.015:return
		var lateral := out.slide(axis)
		var roll := clampf(pole.normalized().cross(lateral).dot(axis)*1.3,-.47,.47)
		pole=pole.normalized().rotated(axis,roll*smoothstep(0.,.20,push))
		var x := (length*length-lower*lower+d*d)/(2.*d)
		var elbow := start_arm+axis*x+pole*sqrt(maxf(0.,length*length-x*x))
		var qa := Quaternion(arm.normalized(),(elbow-start_arm).normalized())*a.basis.get_rotation_quaternion()
		var qb := Quaternion((c.origin-b.origin).normalized(),(c.origin-elbow).normalized())*b.basis.get_rotation_quaternion()
		var collar := sk.get_bone_global_pose(s).basis.get_rotation_quaternion()
		sk.set_bone_pose_position(s,sk.get_bone_pose_position(s)+chest.basis.inverse()*offset)
		sk.set_bone_pose_rotation(ids[1],(collar.inverse()*qa).normalized())
		sk.set_bone_pose_rotation(ids[2],(qa.inverse()*qb).normalized())
		sk.set_bone_pose_rotation(ids[3],(qb.inverse()*c.basis.get_rotation_quaternion()).normalized())
