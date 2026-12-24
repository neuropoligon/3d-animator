extends SceneTree
## Use a generated Godot wardrobe with the goblin's fitted cuirass and GreatSlash.
const Equip = preload("res://sf3d_equip.gd")
const ArmRim = preload("res://sf3d_arm_rim.gd")
var sk: Skeleton3D
var sample: Array = []

func _initialize():
	run.call_deferred()

# //#GPT: sample after all modifiers; reading later would return the unmodified animation.
func capture():
	sample = []
	for side in ["left","right"]:
		for suffix in ["arm","hand"]:
			sample.append(sk.get_bone_global_pose(Equip._bone_named(sk,side+suffix)))

# //#GPT: both masks must retain the shoulder without changing unrelated cuts or saved data.
func intact_armholes() -> bool:
	var zones := ArmRim.armhole_zones(sk,Transform3D.IDENTITY,Equip._bone_named)
	if zones.size()!=2:return false
	var far_key := Vector3i(0,-1000,0)
	var mask := {far_key:true}
	for zone in zones:
		mask[Vector3i((zone[0]*1000).round())]=true
		mask[Vector3i((zone[1]*1000).round())]=true
	var result := ArmRim.protect_armholes(mask,zones)
	return mask.size()==5 and result.size()==1 and result.has(far_key) and ArmRim.protect_armholes(mask,[]).size()==5

# //#GPT: compare the same 40 frames without and with the automatic correction.
func run():
	var room = load("res://wardrobe.tscn").instantiate()
	root.add_child(room)
	for i in 12: await process_frame
	sk = Equip.skeleton_of(room._model)
	if not intact_armholes():
		printerr("Broken armhole protection")
		quit(1)
		return
	var cap = sk.get_node_or_null("SF3DShoulderCap")
	if not cap or cap.pairs.size()!=2 or not room._player.has_animation("GreatSlash"):
		printerr("Missing rigid cuirass or GreatSlash")
		quit(1)
		return
	sk.skeleton_updated.connect(capture)
	room._player.speed_scale = 0.0
	room._player.play("GreatSlash",0.0)
	var displacement := 0.0
	var hand_error := 0.0
	var angle_error := 0.0
	for f in 40:
		room._player.seek(f/30.0,true)
		var original: Array
		for enabled in [false,true]:
			cap.active = enabled
			sample = []
			sk.set_bone_pose_rotation(0,sk.get_bone_pose_rotation(0))
			await process_frame
			await process_frame
			if sample.size()!=4:
				printerr("Missing skeleton update")
				quit(1)
				return
			if not enabled:
				original = sample
				continue
			for i in [0,2]:
				displacement = maxf(displacement,original[i].origin.distance_to(sample[i].origin))
				hand_error = maxf(hand_error,original[i+1].origin.distance_to(sample[i+1].origin))
				angle_error = maxf(angle_error,original[i+1].basis.get_rotation_quaternion().angle_to(sample[i+1].basis.get_rotation_quaternion()))
	Equip.show(room._worn.cuirass,false)
	var detached := not sk.has_node("SF3DShoulderCap")
	Equip.show(room._worn.cuirass,true)
	var attached := sk.has_node("SF3DShoulderCap")
	print("SHOULDER_QA ",[displacement,hand_error,angle_error,detached,attached])
	quit(0 if detached and attached and displacement>.001 and hand_error<.0002 and angle_error<.002 else 1)
