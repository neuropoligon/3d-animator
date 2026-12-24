extends SceneTree
## Run in a generated wardrobe with -- <character.glb> <bracer.mask.json> [glove.mask.json].
const Equip=preload("res://sf3d_equip.gd")

func _initialize():
	call_deferred("run")

# //#GPT: Use the saved masks directly so overlaps exercise the same ownership logic as real outfits.
func layer(sk,kind,path):
	var mi=MeshInstance3D.new()
	mi.set_meta("sf3d_kind",kind)
	mi.set_meta("sf3d_piece",true)
	mi.set_meta("sf3d_mask",Equip._mask_keys(path))
	mi.set_meta("sf3d_press",Equip._mask_press(path))
	sk.add_child(mi)
	return mi

# //#GPT: Count triangles touching either hand, including the fingers and the transition at the wrist.
func counts(body,sk):
	var full=body.get_meta("sf3d_body_mesh",body.mesh)
	var hands=0
	var total=0
	for s in full.get_surface_count():
		var a=full.surface_get_arrays(s)
		var mask=Equip._region_mask(body,sk,s,a,true)
		var indices=body.mesh.surface_get_arrays(s)[Mesh.ARRAY_INDEX]
		if indices==null:indices=PackedInt32Array(range(a[0].size()))
		total+=indices.size()/3
		if mask.is_empty():continue
		for i in range(0,indices.size(),3):
			if mask[indices[i]] or mask[indices[i+1]] or mask[indices[i+2]]:hands+=1
	return [hands,total]

# //#GPT: A bracer may cut the forearm, while glove visibility alone controls hand cuts.
func run():
	var args=OS.get_cmdline_user_args()
	var doc=GLTFDocument.new()
	var state=GLTFState.new()
	if args.size()<2 or doc.append_from_file(args[0],state)!=OK:quit(1);return
	var model=doc.generate_scene(state)
	root.add_child(model)
	await process_frame
	var sk=Equip.skeleton_of(model)
	var body=Equip._skin_mesh(model)
	var initial=counts(body,sk)
	var bracer=layer(sk,"bracer",args[1])
	Equip._hide_body(model)
	var protected=counts(body,sk)
	print("BRACER ",initial," ",protected)
	if initial[0]==0 or protected[0]!=initial[0]:quit(2);return
	if bracer.get_meta("sf3d_mask").is_empty():
		if bracer.get_meta("sf3d_press").is_empty():quit(6);return
	elif protected[1]>=initial[1]:quit(7);return
	if args.size()>2:
		var original=bracer.get_meta("sf3d_mask")
		# Deliberately cover the entire glove area with the bracer to exercise owner filtering.
		bracer.set_meta("sf3d_mask",Equip._mask_keys(args[2]))
		Equip._hide_body(model)
		if counts(body,sk)[0]!=initial[0]:quit(8);return
		var glove=layer(sk,"glove",args[2])
		Equip._hide_body(model)
		var both=counts(body,sk)
		bracer.visible=false
		Equip._hide_body(model)
		var alone=counts(body,sk)
		print("GLOVE ",both," ",alone)
		if both[0]>=initial[0] or both[0]!=alone[0]:quit(3);return
		bracer.visible=true
		glove.visible=false
		bracer.set_meta("sf3d_mask",original)
		Equip._hide_body(model)
		if counts(body,sk)!=protected:quit(4);return
	bracer.visible=false
	Equip._hide_body(model)
	if counts(body,sk)!=initial:quit(5);return
	print("HAND_MASK_OK")
	quit()
