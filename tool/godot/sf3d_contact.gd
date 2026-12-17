extends RefCounted
const E = preload("res://sf3d_equip.gd")
## Compress only the inner cloth along the worn upper arm and thigh shells.
const PATCH = """
uniform vec4 sleeve_start[4];
uniform vec4 sleeve_end[4];
uniform vec4 sleeve_delta[4];
uniform vec4 sleeve_tip[4];
uniform vec3 sleeve_outward[4];
uniform vec4 sf_skin_section[72];
uniform vec4 sf_skin_frame[4];
uniform vec4 sf_skin_span;
float sf_sample(int slot){
	return sf_skin_section[slot/4][slot%4];
}
float sf_floor_radius(int i,vec3 axis,vec3 radial,float t){
	vec3 u=sf_skin_frame[i].xyz;
	if(dot(u,u)<0.5 || dot(radial,radial)<1e-12) return 0.0;
	vec3 v=cross(normalize(axis),u);
	float x=mod(atan(dot(radial,v),dot(radial,u))*1.9098593171,12.0);
	float y=clamp(sf_skin_frame[i].w+t*sf_skin_span[i],0.0,1.0)*5.0;
	int a=12*(6*i+min(4,int(y)));
	int b=int(x)%12;
	int c=(b+1)%12;
	vec4 r=vec4(sf_sample(a+b),sf_sample(a+c),sf_sample(a+12+b),sf_sample(a+12+c));
	// Unsupported sectors at a cut must not authorize extra pressure on a fitted kit.
	if(any(lessThanEqual(r,vec4(0.0)))) return -1.0;
	return mix(mix(r.x,r.y,fract(x)),mix(r.z,r.w,fract(x)),y-float(min(4,int(y))));
}
void seat_cloth(inout vec3 p, float base_pressure) {
	vec3 correction = vec3(0.0);
	for(int i=0;i<4;i++){
		vec4 a=sleeve_start[i], b=sleeve_end[i];
		if(a.w<=0.0) continue;
		vec3 axis=b.xyz-a.xyz;
		float t=dot(p-a.xyz,axis)/max(dot(axis,axis),1e-10);
		vec3 radial=p-a.xyz-axis*t;
		float r=length(radial)/a.w;
		float cover=smoothstep(-0.15,0.12,t)*(1.0-smoothstep(0.83,1.08,t));
		float load=cover*smoothstep(0.25,0.7,r)*(1.0-smoothstep(1.05,1.4,r));
		float band=smoothstep(0.15,0.37,t)*(1.0-smoothstep(0.76,0.97,t));
		// A kit panel already hugs the skin. Do not pull either inner thigh across the gap.
		float lateral=dot(radial,sleeve_outward[i])/max(length(radial),1e-6);
		if(base_pressure==0.0){
			band*=smoothstep(-0.95,-0.65,lateral)*smoothstep(0.38,0.96,sleeve_tip[i].w);
		}
		// Avoid competing with the groin guard and hip crease tuck on the inner leg.
		if(base_pressure>0.0 && dot(sleeve_outward[i],sleeve_outward[i])>0.5){
			band*=smoothstep(-0.45,0.12,lateral)*smoothstep(0.25,0.47,t);
		}
		vec3 slide=mix(sleeve_delta[i].xyz,sleeve_tip[i].xyz,clamp(t,0.0,1.0));
		float approach=max(0.0,-dot(slide,radial)/max(dot(radial,radial),1e-10));
		float extra=band*min(0.105,sleeve_delta[i].w+approach*0.35*smoothstep(0.0,0.02,sleeve_delta[i].w));
		float floor_r=sf_floor_radius(i,axis,radial,t);
		float base=load*b.w*base_pressure;
		float add=(floor_r<0.0 && base_pressure==0.0)?0.0:load*extra;
		if(floor_r>0.0){
			float free_space=1.0-(floor_r+a.w*0.012)/max(length(radial),1e-6);
			add=min(add,max(0.0,free_space-base));
		}
		vec3 shift=radial*(base+add);
		if(dot(shift,shift)>dot(correction,correction)) correction=shift;
	}
	p-=correction;
}
"""
var spans := []

# //#GPT: Cache nearby skin vertices in the limb frame, including their real bind weights.
const RINGS := 6
const SECTORS := 12
var skin_body: MeshInstance3D
var skin_source: Mesh
var probes := []

static func transverse(axis: Vector3, hint: Vector3) -> Vector3:
	var side := hint-axis*hint.dot(axis)
	if side.length_squared()<0.00001:
		side=axis.cross(Vector3.UP if absf(axis.y)<0.9 else Vector3.RIGHT)
	return side.normalized()

func rebuild(rig: Skeleton3D) -> void:
	probes.clear()
	skin_source=skin_body.mesh
	var skin := skin_body.skin
	var lookup := PackedInt32Array()
	for i in skin.get_bind_count():
		var name := skin.get_bind_name(i)
		lookup.append(rig.find_bone(name) if name!=&"" else skin.get_bind_bone(i))
	for pair in spans:
		var rest := rig.get_bone_global_rest(pair[0])
		var line := rig.get_bone_global_rest(pair[1]).origin-rest.origin
		var axis := line.normalized()
		var u := transverse(axis,Vector3.RIGHT)
		var v := axis.cross(u)
		var best := PackedFloat32Array()
		best.resize(RINGS*SECTORS)
		best.fill(INF)
		var cells := []
		cells.resize(best.size())
		probes.append([cells,rest.basis.inverse()*u])
		for surface in skin_source.get_surface_count():
			var arrays := skin_source.surface_get_arrays(surface)
			if arrays[Mesh.ARRAY_BONES]==null: continue
			var vertices: PackedVector3Array = arrays[Mesh.ARRAY_VERTEX]
			var bones: PackedInt32Array = arrays[Mesh.ARRAY_BONES]
			var weights: PackedFloat32Array = arrays[Mesh.ARRAY_WEIGHTS]
			var stride: int = weights.size()/vertices.size()
			var used := PackedByteArray()
			used.resize(vertices.size())
			if arrays[Mesh.ARRAY_INDEX]==null: used.fill(1)
			else:
				for index in arrays[Mesh.ARRAY_INDEX]: used[index]=1
			for i in vertices.size():
				if not used[i]: continue
				var base := i*stride
				var influence := 0.0
				for k in stride:
					if lookup[bones[base+k]]==pair[0]: influence+=weights[base+k]
				if influence<0.5: continue
				var links := []
				var point := Vector3.ZERO
				var total := 0.0
				for k in stride:
					var w := weights[base+k]
					if w<=0.0: continue
					var bind := bones[base+k]
					var joint := lookup[bind]
					if joint<0 or joint>=rig.get_bone_count(): continue
					var local := skin.get_bind_pose(bind)*vertices[i]
					links.append([joint,local,w])
					point+=(rig.get_bone_global_rest(joint)*local)*w
					total+=w
				if absf(total-1.0)>0.001: continue
				var rel := point-rest.origin
				var t := rel.dot(line)/line.length_squared()
				if t<0.0 or t>1.0: continue
				var row := t*(RINGS-1)
				var col := atan2(rel.dot(v),rel.dot(u))*SECTORS/TAU
				var slot := roundi(row)*SECTORS+posmod(roundi(col),SECTORS)
				var score := pow(row-roundf(row),2)+pow(col-roundf(col),2)
				if score<best[slot]:
					cells[slot]=links
					best[slot]=score
	print("SF3D_SKIN_PROFILE ",probes.map(func(p): return p[0].size()-p[0].count(null)))

# //#GPT: Reskin a bounded sample set instead of baking the full body every frame.
func sample_skin(rig: Skeleton3D, tr: Transform3D, values: PackedVector4Array, frames: PackedVector4Array, a: PackedVector4Array, delta: PackedVector4Array) -> void:
	if not is_instance_valid(skin_body) or not skin_body.mesh or not skin_body.skin: return
	if skin_source!=skin_body.mesh: rebuild(rig)
	var matrices := {}
	for i in spans.size():
		if a[i].w<=0.0 or delta[i].w<=0.0: continue
		var pair: Array = spans[i]
		var start := tr*rig.get_bone_global_pose(pair[0])
		var axis := (tr*rig.get_bone_global_pose(pair[1]).origin-start.origin).normalized()
		var u := transverse(axis,start.basis*probes[i][1])
		frames[i]=Vector4(u.x,u.y,u.z,frames[i].w)
		var cells: Array = probes[i][0]
		for k in cells.size():
			if cells[k]==null: continue
			var p := Vector3.ZERO
			for link in cells[k]:
				if not matrices.has(link[0]): matrices[link[0]]=tr*rig.get_bone_global_pose(link[0])
				p+=(matrices[link[0]]*link[1])*link[2]
			var radius := (p-start.origin).cross(axis).length()
			var slot: int = (i*RINGS*SECTORS+k)/4
			var vec := values[slot]
			vec[k%4]=radius
			values[slot]=vec


# //#GPT: Use the actual extent of each higher layer, including separate left and right meshes.
func bind(node, parts: Array, kind: String) -> void:
	var character: Node = node.part.get_meta("sf3d_character",node.rig.get_parent())
	if character: skin_body=E._skin_mesh(character)
	for spec in [["rerebrace","arm","forearm",0.049],["cuisse","upleg","leg",0.074]]:
		if spec[0]=="rerebrace" and kind!="undercloth": continue
		for side in ["left","right"]:
			var id := E._bone_named(node.rig,side+spec[1])
			var end := E._bone_named(node.rig,side+spec[2])
			if id<0 or end<0: continue
			var start: Vector3 = node.rig.get_bone_global_rest(id).origin
			var delta: Vector3 = node.rig.get_bone_global_rest(end).origin-start
			if delta.length_squared()<1e-9: continue
			var radius: float = node.h*spec[3]
			var shells := []
			for mi in parts:
				if mi.get_meta("sf3d_kind")!=spec[0] or mi.get_meta("sf3d_layer")<=node.part.get_meta("sf3d_layer"): continue
				var tr: Transform3D = E._relative(node.rig,mi)
				var low := INF
				var high := -INF
				for s in mi.mesh.get_surface_count():
					for v in mi.mesh.surface_get_arrays(s)[Mesh.ARRAY_VERTEX]:
						var rel: Vector3 = tr*v-start
						var t := rel.dot(delta)/delta.length_squared()
						if (rel-t*delta).length()>radius*1.35: continue
						low=minf(low,t)
						high=maxf(high,t)
				if high-low<0.15: continue
				shells.append([mi,maxf(-0.15,low),minf(1.1,high)])
				if kind=="trousers":
					var watchers: Array = mi.get_meta("sf3d_panel_watch",[])
					if not watchers.has(node): watchers.append(node)
					mi.set_meta("sf3d_panel_watch",watchers)
				if not mi.visibility_changed.is_connected(node.update_pose): mi.visibility_changed.connect(node.update_pose)
			if not shells.is_empty():
				var arm: bool = spec[0]=="rerebrace"
				var ref := E._bone_named(node.rig,"spine2" if arm else "hips")
				spans.append([id,end,radius,shells,arm,ref,arm or kind=="trousers"])

# //#GPT: Measure lift in the torso or pelvis frame, independent of world orientation.
static func load_factor(direction: Vector3, arm: bool) -> float:
	if arm:
		return smoothstep(0.0,0.25,direction.y)*smoothstep(0.58,0.88,absf(direction.x))*smoothstep(-0.18,-0.04,direction.z)
	return smoothstep(0.25,0.84,direction.z)

# //#GPT: Follow the same hinge as the rigid plate, including when seeking in a clip.
static func plate_point(p: Vector3, frame: Transform3D, motion: Transform3D) -> Vector3:
	return frame*(motion*(frame.affine_inverse()*p))

# //#GPT: Keep a shared panel slack unless both covered thighs are lifted and aligned.
static func shared_load(a: PackedVector4Array, b: PackedVector4Array, tip: PackedVector4Array) -> float:
	var u := b[0]-a[0]
	var v := b[1]-a[1]
	var alignment := Vector3(u.x,u.y,u.z).normalized().dot(Vector3(v.x,v.y,v.z).normalized())
	return smoothstep(0.80,0.92,alignment)*minf(tip[0].w,tip[1].w)

# //#GPT: Derive current axes from the skeleton and clear the correction when a shell is hidden.
func drive(node, tr: Transform3D, scale: float) -> void:
	var a := PackedVector4Array()
	var b := PackedVector4Array()
	var delta := PackedVector4Array()
	var tip := PackedVector4Array()
	var radii := PackedVector4Array()
	var frames := PackedVector4Array()
	var lengths := Vector4.ZERO
	radii.resize(72)
	frames.resize(4)
	var outward := PackedVector3Array()
	outward.resize(4)
	delta.resize(4)
	tip.resize(4)
	a.resize(4)
	b.resize(4)
	for i in spans.size():
		var pair: Array = spans[i]
		var start: Vector3 = tr*node.rig.get_bone_global_pose(pair[0]).origin
		var end: Vector3 = tr*node.rig.get_bone_global_pose(pair[1]).origin
		for shell in pair[3]:
			if not is_instance_valid(shell[0]) or not shell[0].visible or shell[2]<=shell[1]: continue
			frames[i]=Vector4(0,0,0,shell[1])
			lengths[i]=shell[2]-shell[1]
			var p := start.lerp(end,shell[1])
			var q := start.lerp(end,shell[2])
			a[i]=Vector4(p.x,p.y,p.z,pair[2]*scale)
			b[i]=Vector4(q.x,q.y,q.z,0.16 if pair[4] else 0.105)
			if pair[5]>=0 and pair[6]:
				var basis: Basis = tr.basis*node.rig.get_bone_global_pose(pair[5]).basis*node.rig.get_bone_global_rest(pair[5]).basis.inverse()
				var relative := (basis.inverse()*(end-start)).normalized()
				if not pair[4]:
					var rest: Transform3D = node.rig.get_bone_global_rest(pair[0])
					var axis: Basis = tr.basis*node.rig.get_bone_global_pose(pair[0]).basis*rest.basis.inverse()
					outward[i]=(axis*Vector3.RIGHT*signf(rest.origin.x)).normalized()
				var flex := load_factor(relative,pair[4])
				var dp := Vector3.ZERO
				var dq := Vector3.ZERO
				if shell[0].has_meta("sf3d_panel_pose"):
					var local: Transform3D = node.part.global_transform.affine_inverse()*shell[0].global_transform
					var motion: Transform3D = shell[0].get_meta("sf3d_panel_pose")
					dp=plate_point(p,local,motion)-p
					dq=plate_point(q,local,motion)-q
				delta[i]=Vector4(dp.x,dp.y,dp.z,flex*(0.085 if pair[4] else 0.065))
				tip[i]=Vector4(dq.x,dq.y,dq.z,smoothstep(-0.84,-0.42,relative.y))
			break
	# A continuous kit sits across both thighs. When the legs scissor there is
	# no common compression direction, so retain the baked fit at the crotch.
	if spans.size()==2 and not spans[0][4] and not spans[1][4] and a[0].w>0.0 and a[1].w>0.0:
		var common := shared_load(a,b,tip)
		for i in 2:
			var endpoint := tip[i]
			endpoint.w=common
			tip[i]=endpoint
	if is_instance_valid(skin_body): sample_skin(node.rig,tr,radii,frames,a,delta)
	for mat in node.surfaces:
		mat.set_shader_parameter("sf_skin_section",radii)
		mat.set_shader_parameter("sf_skin_frame",frames)
		mat.set_shader_parameter("sf_skin_span",lengths)
		mat.set_shader_parameter("sleeve_start",a)
		mat.set_shader_parameter("sleeve_end",b)
		mat.set_shader_parameter("sleeve_delta",delta)
		mat.set_shader_parameter("sleeve_tip",tip)
		mat.set_shader_parameter("sleeve_outward",outward)
