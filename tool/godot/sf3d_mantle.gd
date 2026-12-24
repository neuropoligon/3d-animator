extends Node
## A short, damped mail skirt over the clavicles. The hood remains bone driven.
const E = preload("sf3d_equip.gd")
const Grid = preload("sf3d_mantle_grid.gd")
const PATCH = """
uniform sampler2D sf_mail_map : filter_nearest, repeat_disable;
uniform sampler2D sf_mail_motion : filter_nearest, repeat_disable;
uniform bool sf_mail_active = false;
vec3 sf_mail_point(float packed_id) {
    int id=int(floor(packed_id));
    return texelFetch(sf_mail_motion,ivec2(id%256,id/256),0).xyz*(fract(packed_id)*2.0);
}
void vertex() {
    if (sf_mail_active) {
        vec4 ids=texelFetch(sf_mail_map,ivec2(VERTEX_ID%256,2*(VERTEX_ID/256)),0);
        VERTEX+=sf_mail_point(ids.x)+sf_mail_point(ids.y)+sf_mail_point(ids.z)+sf_mail_point(ids.w);
        ids=texelFetch(sf_mail_map,ivec2(VERTEX_ID%256,2*(VERTEX_ID/256)+1),0);
        VERTEX+=sf_mail_point(ids.x)+sf_mail_point(ids.y)+sf_mail_point(ids.z)+sf_mail_point(ids.w);
    }
"""
var arch_driver := preload("sf3d_head_clearance.gd").ArchSeat.new()
var sleeves := preload("sf3d_sleeve.gd").new()
var rig: Skeleton3D
var cloth: MeshInstance3D
var surface: int
var mat: ShaderMaterial
var player: AnimationPlayer
var pieces := []
var body: MeshInstance3D
var grid: Grid
var state := []
var field: Image
var texture: ImageTexture
var pos := PackedVector3Array()
var vel := PackedVector3Array()
var previous := PackedVector3Array()
var time := -1.0
var clip := ""
var anchors := PackedVector3Array()
var moves := PackedVector3Array()
var poses: Array[Transform3D] = []

# //#GPT: Attach after rigid panels, so a moving pauldron presses the mail in the same frame.
static func attach(room: Node, worn: Dictionary, sk: Skeleton3D, clock: AnimationPlayer) -> void:
	if not sk: return
	var parts := []
	var mantles := []
	for group in worn.values():
		for mi in group:
			if not mi.mesh or not mi.skin: continue
			var kind: String = mi.get_meta("sf3d_kind","")
			if kind in ["coif","pelerine"]: mantles.append(mi)
			if kind in ["hauberk","cuirass","pauldron","rerebrace","undercloth","tunic","vest","gambeson","wraps"]: parts.append(mi)
	if mantles.is_empty(): return
	var skin := E._skin_mesh(room.get("_model"))
	for mi in mantles:
		for s in mi.mesh.get_surface_count():
			var base: Material = mi.mesh.surface_get_material(s)
			if not base or not base.resource_name.to_lower().ends_with("_mail"): continue
			var sm := mi.get_surface_override_material(s) as ShaderMaterial
			if not sm or not sm.shader or not sm.shader.code.contains("void vertex() {"): continue
			if sm.shader.code.contains("sf_mail_map"): continue
			var shader := Shader.new()
			shader.code=sm.shader.code.replace("void vertex() {",PATCH)
			sm.shader=shader
			var d := new()
			d.rig=sk
			d.mat=sm
			d.cloth=mi
			d.surface=s
			d.player=clock
			d.pieces=parts
			d.body=skin
			room.add_child(d)
			d._process(0.0)

# //#GPT: Rebuild only on an outfit change. The source meshes and their skin resources stay shared.
func rebuild(layers: Array) -> void:
	time=-1
	grid=null
	arch_driver.release_arch()
	sleeves.disable()
	mat.set_shader_parameter("sf_mail_active",false)
	var n := E._bone_named(rig,"neck")
	var l := E._bone_named(rig,"leftarm")
	var r := E._bone_named(rig,"rightarm")
	if mini(n,mini(l,r))<0 or surface>=cloth.mesh.get_surface_count(): return
	var g := Grid.new()
	g.rig=rig
	g.neck=rig.get_bone_global_rest(n).origin
	g.span=rig.get_bone_global_rest(l).origin.distance_to(rig.get_bone_global_rest(r).origin)
	if g.span<.00001: return
	if cloth.has_meta("sf3d_mantle_result") and cloth.mesh==cloth.get_meta("sf3d_mantle_result"):
		cloth.mesh=cloth.get_meta("sf3d_mantle_source")
	# //#GPT: The arm guard supports a plate, never a bare cloth mantle.
	var supports := layers
	if not layers.any(func(p): return p.get_meta("sf3d_kind")=="cuirass"):
		supports=layers.filter(func(p): return p.get_meta("sf3d_kind")!="rerebrace")
	preload("sf3d_mantle_fit.gd").new().fit(cloth,surface,rig,g.neck,g.span,supports,body)
	state[0]=cloth.mesh.get_instance_id()
	var panels := layers.filter(func(p): return p.get_meta("sf3d_kind") in ["hauberk","cuirass","pauldron"])
	if not g.build(cloth,surface,panels): return
	grid=g
	sleeves.bind(self,layers)
	if sleeves.material or layers.any(func(p): return p.get_meta("sf3d_kind")=="cuirass"):
		arch_driver.bind_arch(self,layers)
	var count := grid.samples.size()
	field=Image.create_empty(256,ceili(float(count+1)/256),false,Image.FORMAT_RGBAF)
	texture=ImageTexture.create_from_image(field)
	pos.resize(count)
	anchors.resize(count)
	moves.resize(count)
	vel.resize(count)
	previous.resize(count)
	poses.resize(rig.get_bone_count())
	mat.set_shader_parameter("sf_mail_map",grid.lookup)
	mat.set_shader_parameter("sf_mail_motion",texture)
	mat.set_shader_parameter("sf_mail_active",true)
	print("SF3D_MANTLE_GRID ",count," layers ",layers.size())

func point(links: Array) -> Vector3:
	var p := Vector3.ZERO
	for link in links:
		var tr := poses[link[0]]
		p+=tr.basis*link[1]+tr.origin*link[2]
	return p

# //#GPT: Follow the supporting layer immediately, but allow a small delayed return
# of the free edge. A seek or a paused timeline must never accumulate velocity.
func _process(_delta: float) -> void:
	if not is_instance_valid(cloth) or not cloth.visible or not cloth.mesh:
		if not arch_driver.seats.is_empty():
			arch_driver.release_arch()
			state.clear()
		if sleeves.material: sleeves.material.set_shader_parameter("sf_sleeve_on",false)
		time=-1
		return
	var current := [cloth.mesh.get_instance_id()]
	var layers := []
	for part in pieces:
		if is_instance_valid(part) and part.visible and part.mesh:
			current.append(part.mesh.get_instance_id())
			layers.append(part)
	if current!=state:
		state=current
		rebuild(layers)
	if not grid: return
	var label: String = player.assigned_animation if player else ""
	var now := player.current_animation_position if label!="" else 0.0
	var dt := now-time
	var reset: bool = time<0 or label!=clip or dt<0 or dt>.12
	clip=label
	time=now
	var span := grid.span
	var down := (rig.global_transform.basis.inverse()*Vector3.DOWN).normalized()
	var local := (cloth.global_transform.affine_inverse()*rig.global_transform).basis
	for i in poses.size(): poses[i]=rig.get_bone_global_pose(i)
	var panels := {}
	var rigid := false
	for part in layers:
		if part.get_meta("sf3d_kind")=="cuirass": rigid=true
		if part.get_meta("sf3d_kind")=="pauldron":
			var tr: Transform3D = rig.global_transform.affine_inverse()*part.global_transform
			panels[part]=tr*part.get_meta("sf3d_panel_pose",Transform3D.IDENTITY)*tr.affine_inverse()
	for i in grid.samples.size():
		var s: Array = grid.samples[i]
		var anchor := point(s[0])
		var pin: float = s[4]
		var free: float = s[5]
		var pressure := 0.0
		var arch := Vector3.ZERO
		if not s[2].is_empty() and panels.has(s[3]):
			var cap: Vector3 = panels[s[3]]*point(s[2])
			arch=cap-anchor
			var gap := arch.length()/span
			pressure=(1.0-smoothstep(.04,.21,gap))*s[6]
		var support := Vector3.ZERO
		if not s[1].is_empty():
			support=point(s[1])-anchor
		var distance := support.length()/span
		var limit := smoothstep(.032,.092,distance)*(1.0-smoothstep(.20,.35,distance))
		var q: Vector3 = s[9]
		var rear := smoothstep(-.27,-.06,q.z)
		var margin := smoothstep(-.34,-.16,q.y)
		var settle := support*limit*(.045+.48*pressure)*rear*margin
		# //#GPT: Spend only the remaining slack under a moving inner arch.
		# Keep the rear gusset and the folded sleeve lip free to slide.
		if not rigid and pressure>0.0 and distance>.10:
			var slack := smoothstep(.10,.18,distance)*limit
			var crown := smoothstep(-.16,-.02,q.y)*(1.0-smoothstep(.15,.31,absf(q.z)))
			var penetration := arch.dot(support.normalized())/span
			var contact := smoothstep(-.075,.012,penetration)
			settle+=support*(.36 if sleeves.material else .18)*pressure*slack*crown*contact
		# The leading edge rests above the moving sleeve, not at its centre.
		var lip := smoothstep(.10,.24,q.z)*(1.0-smoothstep(-.05,.05,q.y))
		if not s[1].is_empty():
			settle-=down*span*.020*lip*margin*smoothstep(.15,.32,absf(q.x))
		if not s[1].is_empty():
			settle+=rear_cut(s[11],support,arch,span,down,pressure)
		# //#GPT: Draw the side lip towards its backing only within sliding range.
		if sleeves.material and not s[1].is_empty():
			# //#GPT: Let the raised shoulder arch settle onto the sleeve.
			var ridge := smoothstep(.36,.48,absf(q.x))*(1.0-smoothstep(.57,.74,absf(q.x)))
			ridge*=smoothstep(-.16,.01,q.y)*(1.0-smoothstep(.075,.16,q.y))
			ridge*=1.0-smoothstep(.07,.20,absf(q.z))
			settle+=down*span*.046*ridge*smoothstep(.045,.11,distance)
			# //#GPT: The hanging outer corner must follow gravity even
			# when the upper arm faces the camera.
			var flap := smoothstep(.26,.46,absf(q.x))*smoothstep(.085,.20,-q.z)
			flap*=smoothstep(.005,.15,-q.y)*(1.0-smoothstep(.22,.38,-q.y))
			settle+=down*span*.066*flap*smoothstep(.06,.12,distance)
			var edge_zone := smoothstep(.29,.50,absf(q.x))*smoothstep(.02,.18,-q.y)
			var allowance := smoothstep(.11,.21,distance)*(1.0-smoothstep(.23,.37,distance))
			settle+=support*.18*edge_zone*allowance
		if rigid: settle*=.30
		free*=rear*maxf(margin,smoothstep(.25,.42,q.z))
		var target := anchor+pin*(settle+down*span*(.012*free+.003*pressure*rear))
		if reset or (is_zero_approx(dt) and not previous[i].is_equal_approx(target)):
			pos[i]=target
			vel[i]=Vector3.ZERO
		elif dt>.000001:
			var steps := ceili(dt*120.0)
			var step := dt/steps
			for k in steps:
				var p := previous[i].lerp(target,float(k+1)/steps)
				vel[i]+=((p-pos[i])*420.0-vel[i]*34.0)*step
				pos[i]+=vel[i]*step
		previous[i]=target
		var lag := (pos[i]-target).limit_length(span*.026)*pin*free*(1.0-pressure)
		anchors[i]=anchor
		moves[i]=target-anchor+lag
	# //#GPT: Share extension across the mantle before driving the sleeves.
	for pass_id in (3 if sleeves.material else 1): tension()
	sleeves.update(self)
	arch_driver.seat_arch(self,panels)
	for i in moves.size():
		var delta := local*moves[i]
		field.set_pixel((i+1)%256,(i+1)/256,Color(delta.x,delta.y,delta.z,0))
	texture.update(field)

# //#GPT: Redistribute extension to neighbouring rings instead of stretching
# one row of links. Compression is free so the fabric can fold.
func tension() -> void:
	var correction := PackedVector3Array()
	correction.resize(moves.size())
	for i in moves.size():
		for j in grid.samples[i][10]:
			var edge := anchors[i]-anchors[j]
			var rest: float = grid.samples[i][9].distance_to(grid.samples[j][9])*grid.span
			var allowed := maxf(rest*1.025,edge.length()*(.80 if sleeves.material else .94))
			var current := edge+moves[i]-moves[j]
			var size := current.length()
			if size<=allowed or size<1e-8: continue
			var force := current*((size-allowed)/size*.15)
			correction[i]-=force
			correction[j]+=force
	for i in moves.size():
		moves[i]+=correction[i].limit_length(grid.span*.016)*float(grid.samples[i][4])

# //#GPT: Shape the fitted back panel, leaving the crown and front unaltered.
# Slide the hem down the backing. Yield to the plate only along the backing
# normal, so raising an arm cannot drag the edge sideways across the back.
static func rear_cut(cut: float, support: Vector3, arch: Vector3, span: float, down: Vector3, pressure: float) -> Vector3:
	if cut<=0.0 or span<=0.0: return Vector3.ZERO
	var distance := support.length()/span
	var ease := smoothstep(.036,.105,distance)*(1.0-smoothstep(.18,.28,distance))
	var inward := support.normalized()
	var fall := down.slide(inward)
	var space := maxf(0.0,distance-.045)
	var push := clampf(.029+arch.dot(inward)/span,0.0,.045)*pressure
	var tuck := minf(space*.46,.019+push)
	# A compressed side gusset folds up along the sleeve. The central
	# panel still falls freely between the two arches.
	var fold := smoothstep(.16,.68,pressure)
	return ((inward*tuck+fall*.032)*ease-down*.047*fold)*span*cut
