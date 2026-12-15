extends RefCounted
## Only play rotations computed by SF3D, never modify an imported animation resource.
var pairs := []
var player: AnimationPlayer

# //#GPT: bind only matching local tracks, preserving all other animation channels.
func install(pl: AnimationPlayer, worn: Dictionary) -> void:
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
