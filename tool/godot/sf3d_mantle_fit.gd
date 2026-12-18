extends RefCounted
## Cross sections along the shoulder line, in units of shoulder width.
const E = preload("sf3d_equip.gd")
const STEP := .055
const ANGLE := .16
var center: Vector3
var width: float
var surface := {}
var arch := {}

# //#GPT: The projection starts inside the chest. Sample only indexed faces
# so hidden panels and discarded parts of a shirt do not prop up the cape.
func sample(mi: MeshInstance3D, rig: Skeleton3D, body := false, ceiling := false) -> void:
	var mesh: Mesh = mi.get_meta("sf3d_body_mesh",mi.mesh) if body else mi.mesh
	var tr := rig.global_transform.affine_inverse()*mi.global_transform
	for s in mesh.get_surface_count():
		var mat := mesh.surface_get_material(s)
		if not body and mat:
			var label := mat.resource_name.to_lower()
			if label.ends_with("_detail") or label.ends_with("_strap"): continue
		var arrays := mesh.surface_get_arrays(s)
		var v: PackedVector3Array = arrays[Mesh.ARRAY_VERTEX]
		var used := PackedByteArray()
		used.resize(v.size())
		if arrays[Mesh.ARRAY_INDEX]==null: used.fill(1)
		else:
			for i in arrays[Mesh.ARRAY_INDEX]: used[i]=1
		for i in v.size():
			if not used[i]: continue
			var p := (tr*v[i]-center)/width
			if absf(p.x)>.85 or p.y<-.32 or p.y>.47: continue
			var r := Vector2(p.y,p.z).length()
			if r<.06 or r>.82: continue
			var cell := Vector2i(roundi(p.x/STEP),roundi(atan2(p.z,p.y)/ANGLE))
			if ceiling:
				arch[cell]=minf(arch.get(cell,INF),r)
			else: surface[cell]=maxf(surface.get(cell,0.0),r)

# //#GPT: Average nearby occupied bins instead of snapping to isolated triangles.
func radius(x: float, angle: float) -> float:
	var p := Vector2(x/STEP,angle/ANGLE)
	var key := Vector2i(p.round())
	var sum := 0.0
	var total := 0.0
	for dx in range(-2,3):
		for dy in range(-2,3):
			var cell := key+Vector2i(dx,dy)
			if not surface.has(cell): continue
			var w := maxf(0.0,1.0-p.distance_squared_to(Vector2(cell))/5.0)
			sum+=w*w*float(surface[cell])
			total+=w*w
	return sum/total if total>.25 else 0.0

# //#GPT: Let loose mail settle on a thinner layer and expand where a thicker
# one comes through. Preserve the neck opening and the hood above it.
func offset(q: Vector3, mail: bool) -> Vector3:
	var side := smoothstep(.21,.46,absf(q.x))
	var band := smoothstep(.02,.24,-q.y)*(1.0-smoothstep(.48,.72,absf(q.x)))
	if mail:
		# The shoulder of the sleeve sweeps above the rest neckline.
		band=maxf(band,side*smoothstep(-.09,.08,-q.y)*(1.0-smoothstep(.55,.74,absf(q.x))))
	if band<=0.0: return Vector3.ZERO
	var ray := Vector3(0,q.y+.31,q.z)
	var r := ray.length()
	if r<.12: return Vector3.ZERO
	var support := radius(q.x,atan2(ray.z,ray.y))
	if support<=0.0: return Vector3.ZERO
	var gap := r-support
	var reserve := .036
	if mail:
		var rear := smoothstep(.18,.30,-q.z)
		var sleeve := side*smoothstep(.14,.28,absf(q.z))
		reserve+=.024*rear+.060*sleeve
	var lift := clampf(reserve-gap,0.0,.135 if mail else .059)
	if not mail:
		# The sides tuck beneath the arch. Do not lift them with the back panel.
		lift*=1.0-smoothstep(.31,.48,absf(q.x))
	# //#GPT: Cap the expansion at the nearest inner arc. A shallow edge
	# already touching the plate gets no extra thickness from the sleeve.
	if lift>0.0 and not arch.is_empty():
		var uv := Vector2(q.x/STEP,atan2(ray.z,ray.y)/ANGLE)
		var cell := Vector2i(uv.round())
		var room := INF
		for dx in range(-1,2):
			for dy in range(-1,2):
				var bin := cell+Vector2i(dx,dy)
				if arch.has(bin):
					room=minf(room,float(arch[bin])+.018*uv.distance_squared_to(Vector2(bin))-r)
		lift*=smoothstep(.012,.094,room)
	var fall := clampf(gap-.041,0.0,.094)
	var slack := 0.0 if mail else .56
	return ray/r*band*(lift*(.90 if mail else .83)-fall*slack)

# //#GPT: Refit the mesh delivered by clearance, never the last fitted copy.
# One output per layer change. Retain vertex order for the motion lookup.
func fit(mi: MeshInstance3D, index: int, rig: Skeleton3D, neck: Vector3, span: float, layers: Array, body: MeshInstance3D) -> void:
	var own := float(mi.get_meta("sf3d_layer",3.8))
	var mail := layers.any(func(p): return p.get_meta("sf3d_kind","")=="hauberk" and float(p.get_meta("sf3d_layer",2.4))<own)
	center=neck-Vector3.UP*span*.31
	width=span
	var key := []
	for layer in layers:
		if layer.get_meta("sf3d_kind")=="pauldron": continue
		var src: Mesh = layer.get_meta("sf3d_cinch_base",E._as_made(layer))
		key.append([layer.get_instance_id(),src.get_instance_id(),layer.get_meta("sf3d_layer",-1.0)])
	# Reuse only the undisturbed shoulder profile of this exact outfit.
	# Belt recalculation can replace the shirt mesh on re-equipping it.
	var cache: Array = mi.get_meta("sf3d_mantle_profiles",[])
	for entry in cache:
		if entry[0]==key:
			surface=entry[1]
			break
	var cached := not surface.is_empty()
	for layer in layers:
		var kind: String = layer.get_meta("sf3d_kind","")
		if kind=="pauldron":
			sample(layer,rig,false,true)
			continue
		if float(layer.get_meta("sf3d_layer",E.LAYER.get(kind,0.0)))>=own:
			if kind=="cuirass": return
			continue
		# A shirt hidden by mail can be compressed or culled during a toggle.
		# Only the exposed backing may determine the mantle's rest surface.
		if mail and kind!="hauberk": continue
		if not cached: sample(layer,rig)
	if not cached:
		if not mail and is_instance_valid(body) and body.mesh: sample(body,rig,true)
		if cache.size()>=4: cache.pop_front()
		cache.append([key,surface])
		mi.set_meta("sf3d_mantle_profiles",cache)
	var base := mi.mesh
	if surface.is_empty() or not base is ArrayMesh: return
	var tr := E._relative(rig,mi)
	var inv := tr.basis.inverse()
	var arrays := base.surface_get_arrays(index)
	var v: PackedVector3Array = arrays[Mesh.ARRAY_VERTEX]
	var changed := 0
	for i in v.size():
		var q := (tr*v[i]-neck)/span
		var move := offset(q,mail)
		if mail:
			# //#GPT: Ease the collar and front hem, then bring the side lip
			# back towards the sleeve outside the raised central panel.
			var lip := smoothstep(.34,.48,absf(q.x))*(1.0-smoothstep(.57,.72,absf(q.x)))
			move.z+=.017*lip*smoothstep(.15,.28,-q.z)*smoothstep(.04,.16,-q.y)
			var bridge := smoothstep(.075,.24,q.z)*(1.0-smoothstep(.40,.63,q.z))
			var hem := smoothstep(.18,.32,-q.y)*(1.0-smoothstep(.35,.52,absf(q.x)))
			move+=Vector3(0,0,-.045)*hem*smoothstep(.16,.33,-q.z)
			bridge*=smoothstep(-.26,-.06,q.y)*(1.0-smoothstep(.06,.21,q.y))
			move+=Vector3(0,.036,.045)*bridge*(1.0-smoothstep(.23,.44,absf(q.x)))
		if move.length_squared()<1e-10: continue
		v[i]+=inv*move*span
		changed+=1
	if not changed: return
	arrays[Mesh.ARRAY_VERTEX]=v
	if mail: preload("sf3d_mantle_grid.gd").relax_mail(arrays,tr*v,neck,span,true)
	var out := ArrayMesh.new()
	for b in base.get_blend_shape_count():
		out.add_blend_shape(base.get_blend_shape_name(b))
	out.blend_shape_mode=base.blend_shape_mode
	for s in base.get_surface_count():
		var data := arrays if s==index else base.surface_get_arrays(s)
		out.add_surface_from_arrays(base.surface_get_primitive_type(s),data,E._shapes_after(base,s,data[Mesh.ARRAY_VERTEX]),{},Mesh.ARRAY_FLAG_USE_8_BONE_WEIGHTS if data[Mesh.ARRAY_WEIGHTS]!=null and data[Mesh.ARRAY_WEIGHTS].size()==8*data[Mesh.ARRAY_VERTEX].size() else 0)
		out.surface_set_material(s,base.surface_get_material(s))
	mi.set_meta("sf3d_mantle_source",base)
	mi.set_meta("sf3d_mantle_result",out)
	mi.mesh=out
	print("SF3D_MANTLE_SUPPORT ",changed," mail ",mail)
