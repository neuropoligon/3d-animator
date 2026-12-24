extends Node
## A short capsule follows each upper arm. The flexible shoulder panels slide over it after skinning.
const Equip = preload("res://sf3d_equip.gd")
var sk: Skeleton3D
var piece: MeshInstance3D
var arms: Array = []
var spine := -1
var mats: Array[ShaderMaterial] = []

const CONTACT := """
uniform float motion_left;
uniform float motion_right;
uniform vec4 arm_left;
uniform vec4 arm_right;
uniform vec3 elbow_left;
uniform vec3 elbow_right;
uniform vec3 chest_origin;
uniform vec3 torso_up;
uniform float mail_panel;

void bend_panel(inout vec3 p, inout vec3 n, vec4 arm, vec3 elbow, float motion) {
	float r = arm.w;
	if (r <= 0.0 || motion == 0.0) return;
	vec3 axis = elbow - arm.xyz;
	float len = max(length(axis), 1e-6);
	axis /= len;
	// Follow the rising crease under the arm with a gradual falloff into the chest.
	vec3 up = torso_up;
	vec3 lateral_axis = arm.xyz - chest_origin;
	lateral_axis -= up * dot(lateral_axis, up);
	float span = max(length(lateral_axis), 1e-6);
	lateral_axis /= span;
	vec3 local = p-arm.xyz;
	float height = dot(local,up)/r;
	float side = dot(p-chest_origin,lateral_axis)/span;
	float deep = abs(dot(local,cross(lateral_axis,up)))/r;
	float lift = smoothstep(0.08,0.87,dot(axis,up));
	float zone = smoothstep(-3.48,-1.80,height)*(1.0-smoothstep(-1.56,-0.27,height));
	zone *= smoothstep(0.48,0.88,side)*(1.0-smoothstep(0.39,1.14,deep));
	p += (up*0.45+lateral_axis*0.23)*(r*lift*zone*mail_panel*motion);
	float raw = dot(p-arm.xyz,axis);
	float t = clamp(raw/len,0.0,0.70);
	vec3 mid = arm.xyz + axis*(t*len);
	vec3 d = p-mid;
	float radius = r*(1.0-0.23*t);
	float dist = length(d);
	if (dist >= 1.32*radius) return;
	vec3 inside = chest_origin - arm.xyz;
	inside /= max(length(inside),1e-6);
	// A raised arm folds the entire strap toward the torso. A radial push alone
	// sends neighbouring points on opposite sides of the axis in opposite directions.
	vec3 across = inside - axis*dot(inside,axis);
	float lateral = length(across);
	vec3 inward = across/max(lateral,0.001);
	float bend = smoothstep(0.42,0.94,lateral)*smoothstep(-0.75,0.12,raw/radius);
	float radial = dist/radius;
	float bias = bend*(1.0-smoothstep(0.35,1.35,radial));
	vec3 base = d + inward*(bias*radius*0.26);
	vec3 dir = base/max(length(base),1e-6);
	float gap = 1.0-radial;
	float push = (gap+sqrt(gap*gap+0.026))*0.5;
	float fade = 1.0-smoothstep(1.0,1.32,radial);
	vec3 target = dir*(dist+radius*push);
	p += (target-d)*fade*motion;
	n = normalize(mix(n, dir * (dot(n,dir)<0.0 ? -1.0 : 1.0), motion*clamp(push*1.6,0.0,0.6)));
}
"""

# //#GPT: keep the exported rest geometry and weights, applying only animated arm contact.
static func attach(mi: MeshInstance3D, skeleton: Skeleton3D) -> void:
	if mi.get_meta("sf3d_kind", "") != "cuirass" or mi.mesh == null or not skeleton or not mi.skin:
		return
	var node := new()
	node.sk = skeleton
	node.piece = mi
	node.spine = Equip._bone_named(skeleton, "spine")
	for side in ["left","right"]:
		var shoulder := Equip._bone_named(skeleton, side+"arm")
		var elbow := Equip._bone_named(skeleton, side+"forearm")
		if shoulder < 0 or elbow < 0:
			node.free()
			return
		node.arms.append([shoulder, elbow])
	for s in mi.mesh.get_surface_count():
		var mat := mi.mesh.surface_get_material(s)
		var sm := mi.get_surface_override_material(s) as ShaderMaterial
		if not mat or not sm or not sm.shader or not sm.shader.code.contains("void vertex() {"):
			continue
		var label := mat.resource_name.to_lower()
		if not (label.ends_with("_mail") or label.ends_with("_strap") or label.ends_with("_detail")):
			continue
		var sh := Shader.new()
		sh.code = sm.shader.code.replace("void vertex() {", CONTACT + """
void vertex() {
	bend_panel(VERTEX, NORMAL, arm_left, elbow_left, motion_left);
	bend_panel(VERTEX, NORMAL, arm_right, elbow_right, motion_right);
""")
		sm.shader = sh
		sm.set_shader_parameter("mail_panel",1.0 if label.ends_with("_mail") else 0.0)
		node.mats.append(sm)
	if node.mats.is_empty():
		node.free()
		return
	mi.add_child(node)
	skeleton.skeleton_updated.connect(node.update_pose)
	node.update_pose()

# //#GPT: measure arm elevation relative to the moving torso for the mail crease.
func update_pose() -> void:
	var tr := piece.global_transform.affine_inverse() * sk.global_transform
	var values := []
	var centre := Vector3.ZERO
	for pair in arms:
		var a: Vector3 = tr * sk.get_bone_global_pose(pair[0]).origin
		var b: Vector3 = tr * sk.get_bone_global_pose(pair[1]).origin
		centre += 0.5*a
		values.append([a,b])
	var chest: Vector3 = tr * sk.get_bone_global_pose(spine).origin if spine >= 0 else centre
	var up := (centre-chest).normalized()
	for i in 2:
		var a: Vector3 = values[i][0]
		var b: Vector3 = values[i][1]
		var raised := smoothstep(0.10,0.80,(b-a).normalized().dot(up))
		var radius := a.distance_to(b)*lerpf(0.352,0.401,raised)
		var motion := Equip.joint_motion(sk, arms[i][0])
		for mat in mats:
			mat.set_shader_parameter("motion_left" if i==0 else "motion_right", motion)
			mat.set_shader_parameter("arm_left" if i==0 else "arm_right", Vector4(a.x,a.y,a.z,radius))
			mat.set_shader_parameter("elbow_left" if i==0 else "elbow_right",values[i][1])
			if i==0:
				mat.set_shader_parameter("chest_origin",centre)
				mat.set_shader_parameter("torso_up",up)

# //#GPT: identify a single rigid shell with a constant arm/clavicle mix.
# Leave articulated, flexible, combined and already hinged panels on their own tracks.
static func mount(mi: MeshInstance3D, rig: Skeleton3D, side: int) -> Dictionary:
	if mi.skin == null or mi.mesh == null or not mi.transform.is_equal_approx(Transform3D.IDENTITY):
		return {}
	var prefix := "left" if side == 0 else "right"
	var arm := Equip._bone_named(rig,prefix+"arm")
	var elbow := Equip._bone_named(rig,prefix+"forearm")
	var clav := Equip._bone_named(rig,prefix+"shoulder")
	if mini(arm,mini(elbow,clav)) < 0 or rig.get_bone_parent(arm) != clav:
		return {}
	var chest := rig.get_bone_parent(clav)
	if chest < 0:return {}
	var binds := {}
	for i in mi.skin.get_bind_count():
		var name := mi.skin.get_bind_name(i)
		binds[i] = rig.find_bone(name) if name != &"" else mi.skin.get_bind_bone(i)
	var ratio := -1.0
	for s in mi.mesh.get_surface_count():
		var arrays := mi.mesh.surface_get_arrays(s)
		if arrays[Mesh.ARRAY_BONES] == null or arrays[Mesh.ARRAY_WEIGHTS] == null:return {}
		var joints:PackedInt32Array = arrays[Mesh.ARRAY_BONES]
		var weights:PackedFloat32Array = arrays[Mesh.ARRAY_WEIGHTS]
		var count: int = mi.mesh.surface_get_array_len(s)
		var stride := int(joints.size()/maxi(1,count))
		for i in count:
			var blend := 0.0
			for j in stride:
				var k := i*stride+j
				if weights[k]<.001:continue
				var b:int = binds.get(joints[k],-1)
				if b==arm:blend+=weights[k]
				elif b!=clav:return {}
			if ratio<0:ratio=blend
			if absf(blend-ratio)>.01:return {}
	var start := rig.get_bone_global_rest(arm).origin
	var length := start.distance_to(rig.get_bone_global_rest(elbow).origin)
	var bounds := mi.mesh.get_aabb()
	if ratio<.45 or length<.001 or bounds.size.x<.001 or start.distance_to(bounds.get_center())>length*.65:return {}
	return {"arm":arm,"elbow":elbow,"clav":clav,"chest":chest,"ratio":ratio,
		"hand":Equip._bone_named(rig,prefix+"hand"),"start":start,"centre":bounds.get_center(),"length":length,"span":bounds.size.x,
		"points":shell_points(mi.mesh,minf(length,bounds.size.x)),
		"maps":clearance_maps(rig,1.0 if side==0 else -1.0,length)}

# //#GPT: Follow the upper arm even when the clavicle hardly moves and the elbow points forward.
static func follow(rig: Skeleton3D, m: Dictionary, side:int, offsets:Array, pivots:Array, turns:Array) -> void:
	var torso := rig.get_bone_global_pose(m.chest)*rig.get_bone_global_rest(m.chest).affine_inverse()
	var upper := rig.get_bone_global_pose(m.arm)
	var elbow := rig.get_bone_global_pose(m.elbow).origin
	var axis := (elbow-upper.origin).normalized()
	var up := (torso.basis*Vector3.UP).normalized()
	var out := torso.basis.x.normalized()*(1.0 if side==0 else -1.0)
	var base:Vector3 = torso*m.start
	var reach := upper.origin-base
	var raised := smoothstep(-.96,-.52,axis.dot(up))
	var swing := smoothstep(.18,.67,reach.length()/m.length)
	var strength := swing*raised
	var arm_delta := upper*rig.get_bone_global_rest(m.arm).affine_inverse()
	var collar := rig.get_bone_global_pose(m.clav)*rig.get_bone_global_rest(m.clav).affine_inverse()
	var center:Vector3 = (collar*m.centre).lerp(arm_delta*m.centre,m.ratio)
	var anchor:Vector3 = base+reach*.42+out*m.span*.10+up*m.span*.01
	var crown:Vector3 = collar.basis.y.lerp(arm_delta.basis.y,m.ratio).normalized()
	var across:Vector3 = (reach.slide(up).slide(out)/(m.length*.40)).limit_length(1.0)
	# //#GPT: follow an elevated socket up and forward, keeping the cap outside the raised arm.
	var overhead := smoothstep(.27,.70,reach.dot(up)/m.length)*smoothstep(-.30,.38,axis.dot(up))
	var forward := axis.slide(up).slide(out)
	var forearm := Vector3.ZERO
	if m.hand>=0 and rig.get_bone_parent(m.hand)==m.elbow:
		forearm = (rig.get_bone_global_pose(m.hand).origin-elbow).normalized()
	var bend := -axis.dot(forearm) if overhead>0.0 else -1.0
	var fold := smoothstep(.35,.8,bend)
	var advance: Vector3 = reach.slide(out)*.36+(forward*.14+out*.18-axis*fold*.14)*minf(m.length,m.span)
	anchor+=advance*overhead
	var normal := (out+up*(.35-.26*overhead)-across*.76*(1.0-overhead)+forward*.15*overhead).normalized()
	# //#GPT: keep the rolled plate close to the back of the raised arm.
	var front := torso.basis.z.normalized()
	var roll := overhead*smoothstep(.15,.55,axis.dot(front))*(1.0-smoothstep(.02,.46,bend))
	if roll>0.0:
		var rear := (up*axis.dot(front)-front*axis.dot(up)).normalized()
		var seat := upper.origin+(out*.155+rear*.10+axis*.035)*minf(m.span,m.length)
		anchor=anchor.lerp(seat,roll)
		normal=normal.lerp((out*.50+rear*.866).normalized(),roll).normalized()
	var rot := Quaternion(crown,normal)
	var along:Vector3 = collar.basis.x.lerp(arm_delta.basis.x,m.ratio)*(1.0 if side==0 else -1.0)
	var current:Vector3 = (rot*along).slide(normal).normalized()
	var goal:Vector3 = (across+axis*.35+out*.4-up*.16).lerp(axis,overhead).slide(normal).normalized()
	if current.length_squared()>.9 and goal.length_squared()>.9:
		var twist := clampf(current.signed_angle_to(goal,normal),-.85,.85)
		rot = (Quaternion(normal,twist)*rot).normalized()
	if rot.w<0:rot=-rot
	var angle := minf(rot.get_angle(),1.80)
	pivots[side]=center
	if angle>.0001:turns[side]=rot.get_axis()*angle*strength
	offsets[side]+=(anchor-center).limit_length(m.span*.84)*strength
	var mix:=Basis(collar.basis.x.lerp(arm_delta.basis.x,m.ratio),collar.basis.y.lerp(arm_delta.basis.y,m.ratio),
		collar.basis.z.lerp(arm_delta.basis.z,m.ratio))
	# //#GPT: cover the lower armhole only while the crown still clears the joint.
	var lift := strength*smoothstep(-.4,.42,axis.dot(up))*(1.0-overhead)
	if lift>0.0:
		var has_chest := false
		for layer in m.maps:
			if is_instance_valid(layer[0]) and layer[0].is_visible_in_tree() and layer[0].get_meta("sf3d_kind","")=="cuirass":
				has_chest=true
				break
		if has_chest:
			var scale := minf(m.span,m.length)
			var panel := Basis(rot.get_axis(),angle*strength)*mix if angle>.0001 else mix
			var height: float = (center+offsets[side]-upper.origin).dot(up)
			var top := -INF
			var bottom := INF
			for point in m.points:
				var h: float = (panel*point).dot(up)
				top=maxf(top,h)
				bottom=minf(bottom,h)
			var spare := maxf(0.0,height+top-scale*.19)
			var gap := clampf((center+offsets[side]-base).dot(up)+bottom+scale*.52,0.0,scale*.115)
			var drop := minf(spare,gap)*lift
			offsets[side]-=(up+across*.42)*drop
			lift=drop/(scale*.115)
		else:lift=0.0
	var follow := (1.-swing)*smoothstep(.18,.48,axis.dot(front))*smoothstep(.16,.56,-axis.dot(up))*smoothstep(.06,.38,-forearm.dot(up))
	turns[side]+=along.normalized().cross(axis).limit_length(.42)*follow
	offsets[side]+=(out*.05-up*.065)*minf(m.length,m.span)*follow
	clear_rim(rig,m,side,mix,out,offsets,pivots,turns,lift,roll)

# //#GPT: sample the actual shell, retaining protrusions even on densely subdivided plates.
static func shell_points(mesh: Mesh, span: float) -> PackedVector3Array:
	var bins := {}
	var center := mesh.get_aabb().get_center()
	for s in mesh.get_surface_count():
		var points: PackedVector3Array = mesh.surface_get_arrays(s)[Mesh.ARRAY_VERTEX]
		for p in points:
			var delta := p-center
			var k := Vector3i((delta/(span*.16)).round())
			if not bins.has(k) or delta.length_squared()>bins[k].length_squared():
				bins[k]=delta
	return PackedVector3Array(bins.values())

# //#GPT: a lateral depth map in each obstacle's local frame keeps runtime queries bounded.
static func clearance_maps(rig: Skeleton3D, sign_x: float, length: float) -> Array:
	var maps := []
	for item in rig.get_children():
		if not item is MeshInstance3D or not item.mesh:continue
		var kind: String = item.get_meta("sf3d_kind","")
		if kind not in ["helmet","cuirass"]:continue
		var bone := Equip._bone_named(rig,"head" if kind=="helmet" else "spine1")
		if bone<0 and kind=="cuirass":bone=Equip._bone_named(rig,"spine2")
		if bone<0:continue
		var box: AABB = item.transform*item.mesh.get_aabb()
		var step := maxf(length*.095,box.size.length()/64.)
		var width := ceili(box.size.z/step)+5
		var height := ceili(box.size.y/step)+5
		var z0 := box.position.z-2*step
		var y0 := box.position.y-2*step
		var wall := PackedFloat32Array()
		wall.resize(width*height)
		wall.fill(-INF)
		for surface in item.mesh.get_surface_count():
			var pts: PackedVector3Array = item.mesh.surface_get_arrays(surface)[Mesh.ARRAY_VERTEX]
			for pt in pts:
				var p: Vector3 = item.transform*pt
				var k := clampi(roundi((p.y-y0)/step),1,height-2)*width+clampi(roundi((p.z-z0)/step),1,width-2)
				var x := sign_x*p.x
				for d in [0,-1,1,-width,width]:
					wall[k+d]=maxf(wall[k+d],x-(0.0 if d==0 else .45*step))
		maps.append([item,bone,rig.get_bone_global_rest(bone),wall,step,width,height,y0,z0])
	return maps

# //#GPT: limit lateral clearance on a rolled cap so the plate stays seated on the arm.
static func clear_rim(rig: Skeleton3D, m: Dictionary, side: int, basis: Basis, out: Vector3,
		offsets: Array, pivots: Array, turns: Array, lift: float, roll: float) -> void:
	var turn: Vector3 = turns[side]
	var rot := Basis(turn.normalized(),turn.length()) if turn.length()>.00001 else Basis.IDENTITY
	var centre: Vector3 = pivots[side]+offsets[side]
	var scale: float = minf(m.length,m.span)
	var sign_x := 1.0 if side==0 else -1.0
	var pressure := 0.0
	var torque := Vector3.ZERO
	var total := 0.0
	var panel := rot*basis
	for layer in m.maps:
		if not is_instance_valid(layer[0]) or not layer[0].is_visible_in_tree():continue
		var local: Transform3D = layer[2]*rig.get_bone_global_pose(layer[1]).affine_inverse()
		var lateral := sign_x*(local.basis*out).x
		if lateral<.25:continue
		var origin := local*centre
		var tr := local.basis*panel
		var wall: PackedFloat32Array = layer[3]
		var step: float = layer[4]
		var width: int = layer[5]
		for point in m.points:
			var p: Vector3 = origin+tr*point
			# Interpolate positive depths so crossing a grid boundary cannot snap the plate.
			var fy: float = (p.y-layer[7])/step
			var fz: float = (p.z-layer[8])/step
			var y := floori(fy)
			var z := floori(fz)
			if y<0 or y+1>=layer[6] or z<0 or z+1>=width:continue
			var i := y*width+z
			var gap := scale*(.015+.075*roll)-sign_x*p.x
			var lo := lerpf(maxf(0,wall[i]+gap),maxf(0,wall[i+1]+gap),fz-z)
			var hi := lerpf(maxf(0,wall[i+width]+gap),maxf(0,wall[i+width+1]+gap),fz-z)
			var depth := lerpf(lo,hi,fy-y)
			if depth<=0:continue
			var weight := minf(depth/(scale*lateral),.32)
			pressure+=weight*weight
			total+=weight
			torque+=(panel*point).cross(out)*weight*weight
	if total<.0001:return
	var push := minf(.17+.095*lift+.10*roll,pressure/(total+.15)*(1.25+.65*lift+roll))
	var tilt := (torque/(scale*(total+.15))*2.2).limit_length(.20)
	if tilt.length()>.0001:
		var q := (Quaternion(tilt.normalized(),tilt.length())*rot.get_rotation_quaternion()).normalized()
		if q.w<0:q=-q
		turns[side]=q.get_axis()*q.get_angle() if q.get_angle()>.0001 else Vector3.ZERO
	push=lerpf(push,minf(push,.045),smoothstep(.40,1.0,roll))
	offsets[side]+=out*scale*push
