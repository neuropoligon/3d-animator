extends SceneTree
## Generated goblin wardrobe, -- --lining --novolume
const E = preload("res://sf3d_equip.gd")
const Cache = preload("res://sf3d_outfit_cache.gd")
var failed := false

# //#GPT: report all regressions to the headless runner.
func expect(ok: bool, label: String):
	if not ok:
		printerr("CACHE_FAILED ", label)
		failed = true

func _initialize():
	call_deferred("test")

# //#GPT: exercise cached cuts, live facial values, new mask data and source mesh replacement.
func test():
	var room = load("res://wardrobe.tscn").instantiate()
	root.add_child(room)
	await process_frame
	var body = E._skin_mesh(room._model)
	var full = body.get_meta("sf3d_body_mesh")
	var both = body.mesh
	var slot = body.find_blend_shape_by_name("jawOpen")
	body.set_blend_shape_value(slot, 0.42)
	E.show(room._worn.greave, false)
	var single = body.mesh
	E.show(room._worn.greave, true)
	expect(body.mesh == both and single != both, "pair")
	E.show(room._worn.greave, false)
	expect(body.mesh == single, "single")
	expect(is_equal_approx(body.get_blend_shape_value(slot), 0.42), "morph")
	var boot = room._worn.boot[0]
	var mask = boot.get_meta("sf3d_mask")
	boot.set_meta("sf3d_mask", {})
	E._hide_body(room._model)
	expect(body.mesh != single, "mask")
	boot.set_meta("sf3d_mask", mask)
	E._hide_body(room._model)
	expect(body.mesh == single, "mask restored")
	var lod = full.duplicate()
	body.mesh = lod
	E._hide_body(room._model)
	expect(body.get_meta("sf3d_body_mesh") == lod and body.mesh != single, "source")
	for nm in ["character_hero_03", "cuirass_plate_mail", "boot"]:
		E.show(room._worn[nm], false)
	expect(body.mesh == lod, "restore")
	var cache = Cache.new()
	for i in Cache.MAX_ENTRIES:
		cache.remember([i], full, full)
	expect(cache.lookup([0]) == full, "lookup")
	cache.remember([-1], full, full)
	expect(cache.lookup([1]) == null and cache.lookup([0]) == full, "eviction")
	if not failed:
		print("CACHE_OK")
	quit(int(failed))
