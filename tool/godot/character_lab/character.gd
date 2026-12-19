extends Node3D
## SF3D run-time actor. Instantiate once per character, then call configure and apply.
const Evolution = preload("res://evolution.gd")
const EvolutionSkin = preload("res://evolution_skin.gd")
var evolution: Evolution
var _skin_blend: EvolutionSkin
var _transition: Tween
const Support = preload("res://support.gd")
const HumanArms = preload("res://sf3d_human_arm_clearance.gd")
const PilotArms = preload("res://sf3d_orc_arm_clearance.gd")
const BUILD = ["lean", "full", "muscle"]
var config: Dictionary
var values: Dictionary
var model: Node3D
var skeleton: Skeleton3D
var player: AnimationPlayer
var meshes: Array[MeshInstance3D] = []
var equipment: Dictionary = {}
var wardrobe: Dictionary = {}
var _covered: Dictionary = {}
var _rest: Array[Transform3D] = []
var _joints := PackedInt32Array()
var _skins: Dictionary = {}
var _arms
var _feet: Support
var _size: Array = []
var _chitin

# //#GPT: bind the skin on both editor-imported and freshly unpacked models.
func configure(key: String) -> bool:
	var paired := key in ["orc","goblin"] and FileAccess.file_exists("res://evolution.json")
	var path := "res://" + ("evolution" if paired else key)
	config = JSON.parse_string(FileAccess.get_file_as_string(path + ".json"))
	if paired and config.species == "evolution":
		config.species = key
		evolution = Evolution.new(config)
		config.initial.evolution = 100 if key == "orc" else 0
	if config.get("version") != 1 or config.species != key:
		return false
	if ResourceLoader.exists(path + ".glb", "PackedScene"):
		model = load(path + ".glb").instantiate()
	else:
		var document := GLTFDocument.new()
		var state := GLTFState.new()
		if document.append_from_file(path + ".glb", state) != OK:
			return false
		model = document.generate_scene(state, 360 if key == "human" else 60, true, false)
	if not model:
		return false
	add_child(model)
	skeleton = model.find_children("*","Skeleton3D",true,false)[0]
	player = model.find_children("*","AnimationPlayer",true,false)[0]
	for name_in_rig in config.names:
		var i := skeleton.find_bone(name_in_rig)
		if i < 0:
			push_error("Missing joint " + name_in_rig)
			return false
		_joints.append(i)
		_rest.append(skeleton.get_bone_rest(i))
	var body: MeshInstance3D
	# //#GPT: discover the exported library items. Older leather sets have no manifest.
	wardrobe=config.get("wardrobe",{"bracer_leather":{"region":"forearm"},"cuirass_leather":{"region":"torso"}})
	for child: MeshInstance3D in model.find_children("*","MeshInstance3D",true,false):
		if not child.skin:
			continue
		meshes.append(child)
		if wardrobe.has(String(child.name)):
			equipment[String(child.name)]=child
			child.visible=true
		elif String(child.name).begins_with("covered_by_"):
			_covered[String(child.name).trim_prefix("covered_by_")]=child
		elif child.find_blend_shape_by_name("muscle") >= 0:
			body = child
		# Skin resources are shared by scene instances. Never edit the imported resource.
		var original := child.skin
		if not _skins.has(original):
			_skins[original] = original.duplicate()
		child.skin = _skins[original]
		child.extra_cull_margin = 1.0
	if not body or body.find_blend_shape_by_name("size_height") < 0:
		return false
	if evolution:
		_skin_blend = EvolutionSkin.new()
		_skin_blend.prepare(body,skeleton)
		for item in equipment.values()+_covered.values():
			_skin_blend.attach(item)
	_install_takes()
	_feet = Support.new()
	_feet.evolution = evolution
	_feet.player = player
	_feet.tracks = config.tracks
	_feet.root_id = _joints[0]
	_feet.root_z = _rest[0].origin.z
	skeleton.add_child(_feet)
	_arms = HumanArms.new() if key == "human" else PilotArms.new()
	if key != "human":
		_arms.goblin = not evolution and key == "goblin"
	_arms.body = body
	_arms.active = false
	skeleton.add_child(_arms)
	if evolution:
		skeleton.add_child(_skin_blend)
		_fit_gear()
	if config.has("reach") and config.fields.has("chitin"):
		_chitin=preload("res://chitin.gd").new()
		_chitin.bind(body,_covered.values())
	apply(config.initial)
	return true

# //#GPT: use the original keys for the bundled takes even when editor import reduces them.
# Keep any extra animation libraries and unrelated clips available to the caller.
func _install_takes() -> void:
	var library := AnimationLibrary.new()
	if player.has_animation_library(""):
		library = player.get_animation_library("").duplicate()
		player.remove_animation_library("")
	var prefix := str(player.get_node(player.root_node).get_path_to(skeleton)) + ":"
	for key in config.tracks:
		var data: Dictionary = config.tracks[key]
		var take := Animation.new()
		take.length = data.times[-1]
		var root_track := take.add_track(Animation.TYPE_POSITION_3D)
		take.track_set_path(root_track, NodePath(prefix + config.names[0]))
		var xyz: Array = data.pelvis
		for i in data.times.size():
			take.position_track_insert_key(root_track,data.times[i],Vector3(xyz[3*i],xyz[3*i+1],xyz[3*i+2]))
		for joint in data.rotations:
			var track := take.add_track(Animation.TYPE_ROTATION_3D)
			take.track_set_path(track,NodePath(prefix+joint))
			var q: Array = data.rotations[joint]
			for i in data.times.size():
				var j: int = i*4
				take.rotation_track_insert_key(track,data.times[i],Quaternion(q[j],q[j+1],q[j+2],q[j+3]).normalized())
		if library.has_animation(key):
			library.remove_animation(key)
		library.add_animation(key,take)
	player.add_animation_library("",library)

# //#GPT: rebuild from immutable rest data, even when dragging back and forth during a clip.
func _resize() -> void:
	var z: Array
	if evolution:
		evolution.resize(values)
		model.scale = Vector3.ONE * evolution.scale
		_feet.leg_ratio = evolution.legs
		z = evolution.last
	else:
		z = Evolution.factors(config, values)
		model.scale = Vector3.ONE / float(z.pop_front())
		_feet.leg_ratio = z.pop_back()
	_feet.factors = z
	for i in _joints.size():
		var pose := _rest[i]
		if evolution:
			pose.origin = evolution.pose[i]
		else:
			for k in z.size():
				var d: Array = config.shifts[k][i]
				pose.origin += Vector3(d[0], d[1], d[2]) * float(z[k])
		skeleton.set_bone_rest(_joints[i], pose)
		if i != 0 or _feet.clip.is_empty():
			skeleton.set_bone_pose_position(_joints[i], pose.origin)
	for skin: Skin in _skins.values():
		for b in skin.get_bind_count():
			var id := skin.get_bind_bone(b)
			if id < 0:
				id = skeleton.find_bone(skin.get_bind_name(b))
			if id >= 0:
				skin.set_bind_pose(b, skeleton.get_bone_global_rest(id).affine_inverse())
	if evolution:
		_skin_blend.update_rest(skeleton,evolution.blend)
	if not _feet.clip.is_empty():
		player.advance(0)

# //#GPT: apply the same chitin weight to the surface and its material.
func apply(changes: Dictionary) -> void:
	var next := values.duplicate()
	if evolution:
		var progress = changes.get("evolution",next.get("evolution",config.initial.evolution))
		if not (progress is float or progress is int) or not is_finite(progress):
			return
		next.evolution = clampf(progress,0,100)
	if config.has("reference"):
		var reference = changes.get("reference", next.get("reference",0))
		if not (reference is float or reference is int) or not is_finite(reference):
			return
		next.reference=clampf(reference,0,100)
	for k in config.fields + BUILD:
		var v = changes.get(k, next.get(k, config.base.get(k, 0)))
		if not (v is float or v is int) or not is_finite(v):
			return
		if k == "height":
			next[k] = clampi(roundi(v), config.min, config.max)
		elif k in BUILD or k in ["longArms","giant","chitin"]:
			next[k] = clampf(v, 0, 100)
		else:
			next[k] = clampf(v, -config.limits[k], config.limits[k])
	if next.lean > 0 and next.full > 0:
		next["lean" if changes.has("full") else "full"] = 0.0
	values = next
	_arms.proportions = values
	if evolution and config.has("reference"):
		_arms.proportions = values.duplicate()
		if config.reference == "ref_muscular":
			_arms.proportions.muscle = maxf(values.muscle,values.reference)
	var size: Array = []
	for k in config.fields:
		size.append(values[k])
	if evolution:
		size.append(values.evolution)
	if size != _size:
		_size = size
		_resize()
	var lean: float = values.lean * .01
	var full: float = values.full * .01
	var muscle: float = values.muscle * .01
	var weights: Dictionary = config.fixed.duplicate()
	if config.has("reference"):
		weights[config.reference]=values.reference*.01
	if config.species == "human":
		var middle := 1.0 - lean - full
		weights.merge({"lean":lean*(1-muscle),"full":full*(1-muscle),"strong":full*muscle,
			"wiry":lean*muscle,"athletic":middle*(1-absf(2*muscle-1)),
			"muscle":middle*maxf(0,2*muscle-1),"regular":middle*maxf(0,1-2*muscle)},true)
	else:
		weights.merge({"lean":lean,"full":full,"muscle":muscle},true)
	if evolution:
		weights = evolution.shapes(weights)
	else:
		for i in config.fields.size():
			weights["size_"+config.fields[i]] = _feet.factors[i]
		for k in config.correctives:
			var pair: Array = config.correctives[k]
			weights[k] = weights.get(pair[0],0.0) * _feet.factors[int(pair[1])]
	if _chitin:
		_chitin.apply(weights.get("g_size_chitin" if evolution else "size_chitin",0.0))
	for key in equipment:
		if equipment[key].visible:
			weights["lining_"+wardrobe[key].region]=1.0
	for mesh in meshes:
		for i in mesh.get_blend_shape_count():
			mesh.set_blend_shape_value(i, weights.get(String(mesh.mesh.get_blend_shape_name(i)),0.0))

# //#GPT: the modifier stays active on pause. Returning to rest clears the sampled root.
func play(clip: String) -> void:
	if clip.is_empty():
		player.stop()
		_feet.clip = ""
		_arms.active = false
		skeleton.reset_bone_poses()
	elif player.has_animation(clip):
		# //#GPT: sparse takes such as Squat omit the clavicles and fingers animated by Punch.
		player.stop()
		skeleton.reset_bone_poses()
		_feet.clip = clip
		_arms.active = true
		player.get_animation(clip).loop_mode = Animation.LOOP_LINEAR
		player.play(clip, 0.0)
		player.advance(0)

# //#GPT: evolve a moving actor without reloading its model, changing the clip or its time.
func stop_evolution() -> void:
	if _transition and _transition.is_valid():
		_transition.kill()

func evolve_to(percent: float, seconds := 4.0) -> void:
	if not evolution:
		return
	stop_evolution()
	if seconds <= 0.0:
		apply({"evolution":percent})
		return
	_transition = create_tween().set_trans(Tween.TRANS_SINE).set_ease(Tween.EASE_IN_OUT)
	_transition.tween_method(func(t:float): apply({"evolution":t}), float(values.evolution), clampf(percent,0,100), seconds)

# //#GPT: the same presets drive gameplay and the lab. Starting a new form
# cancels any in-flight transformation and starts from the current values.
func grow_to(key:String, seconds:=3.0) -> void:
	if not config.get("reach",{}).has(key):
		return
	stop_evolution()
	_transition=preload("res://long_arms.gd").transition(self,key,seconds)

func evolving() -> bool:
	return _transition and _transition.is_running()

# //#GPT: equipment stays on the animated rig and follows size changes even when hidden.
func equip(key:String, enabled:bool) -> void:
	if equipment.has(key) and equipment[key].visible!=enabled:
		equipment[key].visible=enabled
		_fit_gear()
		apply({})

# //#GPT: covered skin is specific to the fitted item. Restore it on removal,
# including when a profile is loaded in the middle of an evolution.
func _fit_gear() -> void:
	for key in _covered:
		_covered[key].visible=not equipment.has(key) or not equipment[key].visible
	var margin:=0.0
	for key in equipment:
		if equipment[key].visible:
			match wardrobe[key].region:
				"forearm": margin+=.008
				"torso": margin+=.011
				"garment": margin+=.006
				"legs": margin+=.002
	_arms.gear_margin=minf(.031,margin)

func settings() -> Dictionary:
	var worn: Array = []
	for key in equipment:
		if equipment[key].visible:
			worn.append(key)
	return {"version":1,"species":config.species,"values":values.duplicate(),"equipment":worn}

# //#GPT: reject malformed, incompatible or incomplete saves before changing the actor.
# //#GPT: load older profiles with neutral defaults for missing evolution channels.
func restore(data: Variant) -> bool:
	if not data is Dictionary or data.get("version") != 1 or data.get("species") != config.species:
		return false
	var params = data.get("values")
	if not params is Dictionary:
		return false
	params=params.duplicate()
	for field in ["longArms","giant","chitin"]:
		if config.fields.has(field) and not params.has(field):
			params[field]=0
	for k in config.fields + BUILD:
		var v = params.get(k)
		if not (v is int or v is float) or not is_finite(v):
			return false
	if config.has("reference") and not (params.get("reference") is float or params.get("reference") is int):
		return false
	if evolution:
		var v = params.get("evolution",config.initial.evolution)
		if not (v is int or v is float) or not is_finite(v):
			return false
		params = params.duplicate()
		params.evolution = v
	var worn = data.get("equipment",[])
	if not worn is Array:
		return false
	stop_evolution()
	for key in equipment:
		equip(key,key in worn)
	apply(params)
	return true
