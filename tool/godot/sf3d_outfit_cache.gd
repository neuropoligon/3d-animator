extends RefCounted
## Owned by a single wardrobe character. No scene nodes or per-frame morph values retained.
const MAX_BYTES := 192 * 1024 * 1024
const MAX_ENTRIES := 48
var entries: Array = []
var bytes := 0
var building := true
var hits := 0
var misses := 0

# //#GPT: one key per source mesh, skin binding and ordered set of visible mask contributors.
func key(mi: MeshInstance3D, source: Mesh, outfit: Array) -> Array:
	return [mi.get_instance_id(), source.get_instance_id(), mi.skin.get_instance_id() if mi.skin else 0, outfit]

# //#GPT: lift reused meshes to the end of the eviction queue.
func lookup(signature: Array) -> Mesh:
	for i in entries.size():
		if entries[i][0] == signature:
			var entry: Array = entries.pop_at(i)
			entries.append(entry)
			hits += 1
			return entry[1]
	misses += 1
	return null

# //#GPT: bound estimated buffers as well as entry count for bodies with many face and joint shapes.
func remember(signature: Array, result: Mesh, original: Mesh) -> void:
	var cost := 0
	if result != original:
		for s in result.get_surface_count():
			cost += result.surface_get_array_len(s) * (96 + 24 * result.get_blend_shape_count())
			cost += result.surface_get_array_index_len(s) * 4
	if cost > MAX_BYTES:
		return
	while entries.size() >= MAX_ENTRIES or bytes + cost > MAX_BYTES:
		var old: Array = entries.pop_front()
		bytes -= int(old[2])
	entries.append([signature, result, cost])
	bytes += cost
