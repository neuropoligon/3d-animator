extends Node
## Plays SF3D's sampled rigid transforms on independent left and right plates.
var clips: Dictionary
var paired: Dictionary
var chest: MeshInstance3D
var player: AnimationPlayer
var surfaces := []
var panels := []
var mounts := {}
var rig: Skeleton3D

# //#GPT: bind only the specific fitted item that supplied the contact samples.
static func attach(room, pl: AnimationPlayer, worn: Dictionary) -> void:
	_attach_track(room, pl, worn, "res://head_fit.json")
	_attach_track(room, pl, worn, "res://thigh_fit.json")

# //#GPT: Separate tracks let the chest and waist pieces be toggled independently.
static func _attach_track(room, pl: AnimationPlayer, worn: Dictionary, path: String) -> void:
	if not FileAccess.file_exists(path):
		return
	var data = JSON.parse_string(FileAccess.get_file_as_string(path))
	if not data is Dictionary or not worn.has(data.get("item","")):
		return
	_bind(room,pl,worn,data,path)

# //#GPT: share one shader, pose output and lining update with the baked shoulder tracks.
static func _bind(room,pl: AnimationPlayer,worn: Dictionary,data: Dictionary,path: String) -> void:
	var driver := new()
	driver.player = pl
	driver.clips = data.clips
	# //#GPT: Switch to the matching SF3D samples only while the chest is worn.
	var layer: Dictionary = data.get("layer", {})
	var pieces = worn.get(layer.get("item",""), [])
	if not pieces.is_empty():
		driver.chest = pieces[0]
		driver.paired = layer.clips
	for mi in worn[data.item]:
		if not mi.mesh:
			continue
		var bounds: AABB = mi.mesh.get_aabb()
		var side := 0 if bounds.get_center().x > 0 else 1
		if path == "res://thigh_fit.json":
			if not (mi.name.ends_with("_L") or mi.name.ends_with("_R")): continue
			side = 0 if mi.name.ends_with("_L") else 1
		elif bounds.position.x < 0 and bounds.end.x > 0:
			continue
		if path!="res://thigh_fit.json" and mi.get_meta("sf3d_kind","")=="pauldron":
			driver.rig=mi.get_node_or_null(mi.skeleton) as Skeleton3D
			if driver.rig:
				var mount:=preload("sf3d_shoulder.gd").mount(mi,driver.rig,side)
				if not mount.is_empty():driver.mounts[side]=mount
				elif path=="":continue
		driver.panels.append([mi,side])
		for i in mi.mesh.get_surface_count():
			var mat := mi.get_surface_override_material(i) as ShaderMaterial
			if not mat or not mat.shader or not mat.shader.code.contains("void vertex() {"):
				continue
			var sh := Shader.new()
			sh.code = mat.shader.code.replace("void vertex() {", """
uniform vec3 sf_head_clearance;
uniform vec3 sf_cap_pivot;
uniform vec3 sf_cap_turn;
void vertex() {
	float angle = length(sf_cap_turn);
	if (angle > 0.00001) {
		mat3 tilt = mat3(vec3(1.,0.,0.),vec3(0.,1.,0.),vec3(0.,0.,1.));
		vec3 axis = sf_cap_turn / angle;
		mat3 skew = mat3(vec3(0.,axis.z,-axis.y),vec3(-axis.z,0.,axis.x),vec3(axis.y,-axis.x,0.));
		tilt += sin(angle)*skew + (1.-cos(angle))*skew*skew;
		VERTEX = sf_cap_pivot + tilt*(VERTEX-sf_cap_pivot);
		NORMAL = tilt*NORMAL;
		TANGENT = tilt*TANGENT;
		BINORMAL = tilt*BINORMAL;
	}
	VERTEX += sf_head_clearance;
""")
			mat.shader = sh
			driver.surfaces.append([mat,side])
	if driver.surfaces.is_empty() and path=="":
		driver.free()
		return
	room.add_child(driver)
	if not driver.mounts.is_empty():
		driver.set_process(false)
		if driver.chest:driver.chest.visibility_changed.connect(driver._process.bind(0.0))
		driver.rig.skeleton_updated.connect(driver._process.bind(0.0))

# //#GPT: timeline interpolation works for seeking, pausing and replay without accumulating motion.
func _process(_delta: float) -> void:
	var source := paired if is_instance_valid(chest) and chest.is_visible_in_tree() else clips
	# //#GPT: Seeking to the last key can stop playback while the final pose is held.
	var label := player.current_animation
	if label.is_empty() and not player.assigned_animation.is_empty() and player.current_animation_position>0.0:
		label=player.assigned_animation
	var clip = source.get(label)
	var offsets := [Vector3.ZERO,Vector3.ZERO]
	var pivots := [Vector3.ZERO,Vector3.ZERO]
	var turns := [Vector3.ZERO,Vector3.ZERO]
	if clip and not clip.offsets.is_empty():
		var f := clampf((player.current_animation_position-clip.start)*clip.fps,0,clip.offsets.size()-1)
		var a := floori(f)
		var b := mini(a+1,clip.offsets.size()-1)
		for side in 2:
			var u = clip.offsets[a][side]
			var v = clip.offsets[b][side]
			offsets[side] = Vector3(u[0],u[1],u[2]).lerp(Vector3(v[0],v[1],v[2]),f-a)
			# //#GPT: The application supplies the rotation vector and pivot. Older tracks only translate.
			if clip.has("hinges") and clip.hinges.size() == clip.offsets.size():
				var x = clip.hinges[a][side]
				var y = clip.hinges[b][side]
				pivots[side] = Vector3(x[0],x[1],x[2]).lerp(Vector3(y[0],y[1],y[2]),f-a)
				turns[side] = Vector3(x[3],x[4],x[5]).lerp(Vector3(y[3],y[4],y[5]),f-a)
	# //#GPT: baked hinges supersede live positioning, including frames at zero rotation.
	if not paired.get(label,{}).has("hinges") and (not clip or not clip.has("hinges")):
		for side in mounts:
			preload("sf3d_shoulder.gd").follow(rig,mounts[side],side,offsets,pivots,turns)
	# //#GPT: Publish the sampled rigid transform to the lining in the same frame.
	var refresh := {}
	for panel in panels:
		var mi: MeshInstance3D = panel[0]
		if not is_instance_valid(mi): continue
		var side: int = panel[1]
		var turn: Vector3 = turns[side]
		var rot := Basis(turn.normalized(),turn.length()) if turn.length()>0.00001 else Basis.IDENTITY
		var pivot: Vector3 = pivots[side]
		mi.set_meta("sf3d_panel_pose",Transform3D(rot,pivot-rot*pivot+offsets[side]))
		for watcher in mi.get_meta("sf3d_panel_watch",[]):
			if is_instance_valid(watcher): refresh[watcher]=true
	for watcher in refresh: watcher.update_pose()
	for pair in surfaces:
		pair[0].set_shader_parameter("sf_head_clearance",offsets[pair[1]])
		pair[0].set_shader_parameter("sf_cap_turn",turns[pair[1]])
		pair[0].set_shader_parameter("sf_cap_pivot",pivots[pair[1]])

# //#GPT: Bind stations to a single side of the shoulder. The correction
# follows the moving outer mantle, after the helmet-clearance track.
class ArchSeat:
	const SEAT = """
uniform sampler2D sf_arch_uv : filter_nearest, repeat_disable;
uniform sampler2D sf_arch_motion : filter_nearest, repeat_disable;
uniform bool sf_arch_active = false;
vec3 arch_point(float packed_id) {
	int k=int(packed_id);
	return texelFetch(sf_arch_motion,ivec2(k%256,k/256),0).xyz*(fract(packed_id)*2.);
}
void seat_arch(inout vec3 p,int id) {
	if (!sf_arch_active) return;
	for(int n=0;n<6;n++){
		vec4 uv=texelFetch(sf_arch_uv,ivec2(id%256,6*(id/256)+n),0);
		p+=arch_point(uv.x)+arch_point(uv.y)+arch_point(uv.z)+arch_point(uv.w);
	}
}
"""
	var seats := []
	var backing := []
	var last_pose := []

	# //#GPT: Include the actual breastplate and upper arm under a steel arch.
	# Each sample retains its skin binds and any fitted panel transform.
	func bind_backing(driver,parts: Array) -> void:
		var grid=driver.grid
		for part in parts:
			if not part.get_meta("sf3d_kind") in ["cuirass","rerebrace"] or not part.skin: continue
			var bins := {}
			for s in part.mesh.get_surface_count():
				var mat=part.mesh.surface_get_material(s)
				if mat and mat.resource_name.to_lower().get_slice(".",0).ends_with("_plate"):
					grid.collect(part,s,grid.span*.065,bins,PackedVector3Array())
			for group in bins.values():
				var origin := Vector3.ZERO
				for e in group: origin+=e[0]
				origin/=group.size()
				var q: Vector3=(origin-grid.neck)/grid.span
				if q.y<-.46 or absf(q.x)<.16: continue
				var links: Array=grid.anchor(group,origin,grid.span*.06)
				if not links.is_empty(): backing.append([part,links,q])


	# //#GPT: Keep seams, rolled edges and trim on one continuous field.
	func bind_arch(driver,parts: Array) -> void:
		release_arch()
		var grid=driver.grid
		var step: float=grid.span*.070
		if parts.any(func(p): return p.get_meta("sf3d_kind")=="cuirass"):
			bind_backing(driver,parts)
		for mi in parts:
			if mi.get_meta("sf3d_kind")!="pauldron" or not mi.skin: continue
			var bins := {}
			var surfaces := []
			for s in mi.mesh.get_surface_count():
				var sm=mi.get_surface_override_material(s)
				if not sm is ShaderMaterial or not sm.shader: continue
				var mat=mi.mesh.surface_get_material(s)
				var points := PackedVector3Array()
				var plate: bool=mat!=null and mat.resource_name.to_lower().get_slice(".",0).ends_with("_plate")
				grid.collect(mi,s,step,bins if plate else {},points)
				if not points.is_empty(): surfaces.append([sm,points])
			var centers := PackedVector3Array()
			var stations := []
			for group in bins.values():
				var origin := Vector3.ZERO
				for e in group: origin+=e[0]
				origin/=group.size()
				var links: Array=grid.anchor(group,origin,step)
				if links.is_empty(): continue
				var close := PackedInt32Array()
				var q: Vector3=(origin-grid.neck)/grid.span
				for j in grid.samples.size():
					var ref: Vector3=grid.samples[j][9]
					if ref.y<.16 and ref.x*q.x>0 and ref.distance_squared_to(q)<.105:
						close.append(j)
				for j in backing.size():
					var ref: Vector3=backing[j][2]
					if ref.x*q.x>0 and ref.distance_squared_to(q)<.15:
						close.append(grid.samples.size()+j)
				centers.append(origin)
				# //#GPT: The front arch can settle. The inside rear edge must
				# open away from the neck, leaving the helmet track in control.
				var front := 1.0-smoothstep(-.18,.055,q.z)
				# Keep the low front corners free at the sleeve during arm descent.
				var seat := front*smoothstep(.23,.39,absf(q.x))*smoothstep(-.17,-.045,q.y)
				var collar := (1.0-front)*(1.0-smoothstep(.39,.57,absf(q.x)))
				if not backing.is_empty():
					seat=smoothstep(.35,.57,absf(q.x))
					collar=0.0
				var axes := []
				var outward := Vector3(signf(q.x)*.82,.70,.25).normalized()
				for link in links:
					var rest: Basis=driver.rig.get_bone_global_rest(link[0]).basis
					axes.append([link[0],rest.inverse()*outward*link[2]])
				stations.append([links,close,seat,collar,axes])
			if centers.size()<4 or centers.size()>2048: continue
			var image := Image.create_empty(256,ceili((centers.size()+1)/256.0),false,Image.FORMAT_RGBAF)
			var texture := ImageTexture.create_from_image(image)
			var materials := []
			for pair in surfaces:
				var sm: ShaderMaterial=pair[0]
				var key := "vec4 v = MODELVIEW_MATRIX * vec4(VERTEX"
				if not sm.shader.code.contains(key): continue
				if not sm.shader.code.contains("sf_arch_uv"):
					var shader := Shader.new()
					shader.code=sm.shader.code.replace("void vertex() {",SEAT+"void vertex() {").replace(key,"seat_arch(VERTEX,VERTEX_ID);\n"+key)
					sm.shader=shader
				sm.set_shader_parameter("sf_arch_uv",lookup(pair[1],centers,step,grid.neck,grid.span))
				sm.set_shader_parameter("sf_arch_motion",texture)
				materials.append(sm)
			seats.append([mi,materials,stations,image,texture])
		if not seats.is_empty(): print("SF3D_ARCH_SEATS ",seats.size())

	# //#GPT: Spread the load over adjacent ribs and duplicated UVs to preserve the dome.
	func lookup(v: PackedVector3Array,centers: PackedVector3Array,step: float,neck: Vector3,span: float) -> ImageTexture:
		# Each RGBA row holds four station indices with fractional weights.
		var image := Image.create_empty(256,6*ceili(v.size()/256.0),false,Image.FORMAT_RGBAF)
		var best := PackedFloat32Array()
		var ids := PackedInt32Array()
		best.resize(25)
		ids.resize(25)
		for i in v.size():
			best.fill(step*step*16.0)
			ids.fill(0)
			for k in centers.size():
				var d := v[i].distance_squared_to(centers[k])
				if d>=best[24]: continue
				var h := 24
				while h>0 and d<best[h-1]:
					best[h]=best[h-1]
					ids[h]=ids[h-1]
					h-=1
				best[h]=d
				ids[h]=k+1
			var total := 0.0
			for k in 24:
				var w := maxf(0.0,1.0-best[k]/maxf(best[24],1e-12))
				best[k]=w*w
				total+=best[k]
			var q := (v[i]-neck)/span
			var crown := smoothstep(.042,.10,q.y)*(1.0-smoothstep(.38,.47,absf(q.x)))
			if backing.is_empty():
				var corner := smoothstep(.075,.17,-q.y)*smoothstep(.17,.30,-q.z)
				crown=maxf(crown,corner*.76)
			for k in 24: best[k]=ids[k]+best[k]*.5*(1.0-crown)/maxf(.25,total)
			for n in 6:
				var r := n*4
				image.set_pixel(i%256,6*(i/256)+n,Color(best[r],best[r+1],best[r+2],best[r+3]))
		return ImageTexture.create_from_image(image)

	# //#GPT: Measure in pose space. Average the nearest support directions
	# and reserve room for the wall thickness and motion of both layers.
	func seat_arch(driver,panels: Dictionary) -> void:
		if seats.is_empty(): return
		var span: float=driver.grid.span
		# //#GPT: Pausing and repeated skeleton updates must not rescan the same pose.
		var transforms := {}
		for sample in backing:
			var part: MeshInstance3D=sample[0]
			if not transforms.has(part):
				var tr: Transform3D=driver.rig.global_transform.affine_inverse()*part.global_transform
				transforms[part]=tr*part.get_meta("sf3d_panel_pose",Transform3D.IDENTITY)*tr.affine_inverse()
		var pose := [driver.poses,driver.moves,panels,transforms]
		for seat in seats:
			pose.append(seat[0].global_transform.affine_inverse()*driver.rig.global_transform)
		if pose==last_pose: return
		last_pose=pose
		last_pose[0]=driver.poses.duplicate()
		last_pose[1]=driver.moves.duplicate()
		var fabric := PackedVector3Array()
		for j in driver.anchors.size(): fabric.append(driver.anchors[j]+driver.moves[j])
		for sample in backing:
			fabric.append(transforms[sample[0]]*driver.point(sample[1]))
		for seat in seats:
			var mi: MeshInstance3D=seat[0]
			if not panels.has(mi): continue
			var frame: Transform3D=panels[mi]
			var local: Basis=(mi.global_transform.affine_inverse()*driver.rig.global_transform).basis
			for i in seat[2].size():
				var station: Array=seat[2][i]
				var peak: Vector3=frame*driver.point(station[0])
				var gap := .34*span
				for j in station[1]: gap=minf(gap,peak.distance_to(fabric[j]))
				var push := Vector3.ZERO
				# The rear edge floats when the arm drops. Only take up
				# slack after the collar has cleared the nearest rings.
				var free := smoothstep(.079,.132,gap/span)
				var amount: float=station[2]+station[3]*free*.9
				if amount>0 and gap>.048*span and gap<.34*span:
					for j in station[1]:
						var diff := fabric[j]-peak
						var w := 1.0-smoothstep(gap,gap+.055*span,diff.length())
						push+=diff*w*w
					var depth := minf(.096,gap/span-.048)*(1.0-smoothstep(.225,.34,gap/span))
					if not backing.is_empty():
						depth=clampf(gap/span-.097,0,.112)*(1.0-smoothstep(.28,.34,gap/span))
					push=local*(push.normalized()*depth*span*amount)
				if station[3]>0 and gap<.16*span:
					var outward := Vector3.ZERO
					for axis in station[4]: outward+=driver.poses[axis[0]].basis*axis[1]
					var ease: float=station[3]*(1.0-free)
					push+=local*(frame.basis*outward.normalized())*(ease*span*.032)
				seat[3].set_pixel((i+1)%256,(i+1)/256,Color(push.x,push.y,push.z))
			seat[4].update(seat[3])
			for sm in seat[1]: sm.set_shader_parameter("sf_arch_active",true)

	# //#GPT: Restore the unmodified track when the mantle is removed.
	func release_arch() -> void:
		for seat in seats:
			for sm in seat[1]: sm.set_shader_parameter("sf_arch_active",false)
		seats.clear()
		backing.clear()
		last_pose.clear()
