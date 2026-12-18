extends RefCounted
## The mantle and the root of each mail sleeve share contact samples.
## Leave the hanging cuffs, neckline and the open armholes alone.
const E = preload("sf3d_equip.gd")
const UNIFORMS = """
uniform sampler2D sf_sleeve_links : filter_nearest, repeat_disable;
uniform sampler2D sf_sleeve_moves : filter_nearest, repeat_disable;
uniform bool sf_sleeve_on = false;
vec3 sleeve_sample(float link_id) {
	int k = int(link_id);
	return texelFetch(sf_sleeve_moves,ivec2(k%256,k/256),0).xyz*(fract(link_id)*2.0);
}
"""
const APPLY = """
	if (sf_sleeve_on) {
		vec4 links=texelFetch(sf_sleeve_links,ivec2(VERTEX_ID%256,VERTEX_ID/256),0);
		VERTEX+=sleeve_sample(links.x)+sleeve_sample(links.y)+sleeve_sample(links.z)+sleeve_sample(links.w);
	}
"""
var material: ShaderMaterial
var sleeve: MeshInstance3D
var field: Image
var texture: ImageTexture
var contacts := []

func disable() -> void:
	if material: material.set_shader_parameter("sf_sleeve_on",false)
	material=null
	contacts.clear()

# //#GPT: Bind to the actual fitted sleeve, using common rest positions at UV seams.
func bind(driver, panels: Array) -> void:
	var mail := panels.filter(func(p): return p.get_meta("sf3d_kind")=="hauberk")
	if mail.size()!=1 or panels.any(func(p): return p.get_meta("sf3d_kind")=="cuirass"): return
	sleeve=mail[0]
	if sleeve.get_meta("sf3d_layer",2.4)>=driver.cloth.get_meta("sf3d_layer",3.8): return
	for s in sleeve.mesh.get_surface_count():
		var base := sleeve.mesh.surface_get_material(s)
		if not base or not base.resource_name.to_lower().ends_with("_mail"): continue
		var m := sleeve.get_surface_override_material(s) as ShaderMaterial
		var hook := "vec4 v = MODELVIEW_MATRIX * vec4(VERTEX"
		if not m or not m.shader or not m.shader.code.contains(hook): continue
		if not m.shader.code.contains("sf_sleeve_links"):
			var shader := Shader.new()
			shader.code=m.shader.code.replace("void vertex() {",UNIFORMS+"void vertex() {").replace(hook,APPLY+hook)
			m.shader=shader
		material=m
		map_points(driver,s)
		return

func map_points(driver,s: int) -> void:
	var grid = driver.grid
	var rig: Skeleton3D = driver.rig
	var centers := PackedVector3Array()
	var span: float = grid.span
	for i in grid.samples.size():
		var sample: Array = grid.samples[i]
		var q: Vector3 = sample[9]
		if sample[1].is_empty() or absf(q.x)<.14 or q.y<-.31 or q.y>.15: continue
		var p := Vector3.ZERO
		for link in sample[1]:
			var tr := rig.get_bone_global_rest(link[0])
			p+=tr.basis*link[1]+tr.origin*link[2]
		var delta: Vector3 = grid.neck+q*span-p
		var normal := Vector3(0,q.y+.24,q.z).normalized()
		if delta.dot(normal)<-span*.04 or delta.length()>span*.15: continue
		var axes := []
		for link in sample[1]:
			axes.append([link[0],rig.get_bone_global_rest(link[0]).basis.inverse()*normal*link[2]])
		contacts.append([i,axes])
		centers.append(p)
	if centers.is_empty(): return
	var v: PackedVector3Array = E._relative(rig,sleeve)*sleeve.mesh.surface_get_arrays(s)[Mesh.ARRAY_VERTEX]
	var lookup := Image.create_empty(256,ceili(float(v.size())/256),false,Image.FORMAT_RGBAF)
	var best := PackedFloat32Array([0,0,0,0,0])
	var ids := PackedInt32Array([0,0,0,0,0])
	for j in v.size():
		var q: Vector3 = (v[j]-grid.neck)/span
		if q.y<-.38 or q.y>.2 or absf(q.x)>.84: continue
		best.fill(span*span*.0225)
		ids.fill(0)
		for k in centers.size():
			var d := v[j].distance_squared_to(centers[k])
			if d>=best[4]: continue
			var h := 4
			while h>0 and d<best[h-1]:
				best[h]=best[h-1]
				ids[h]=ids[h-1]
				h-=1
			best[h]=d
			ids[h]=k+1
		var fade := smoothstep(.14,.30,absf(q.x))*(1.0-smoothstep(.57,.79,absf(q.x)))
		var total := 0.0
		for k in 4:
			var w := maxf(0.0,1.0-best[k]/maxf(best[4],1e-12))
			best[k]=w*w
			total+=w*w
		for k in 4: best[k]=ids[k]+best[k]*.5*fade/maxf(.55,total)
		lookup.set_pixel(j%256,j/256,Color(best[0],best[1],best[2],best[3]))
	field=Image.create_empty(256,ceili(float(contacts.size()+1)/256),false,Image.FORMAT_RGBAF)
	texture=ImageTexture.create_from_image(field)
	material.set_shader_parameter("sf_sleeve_links",ImageTexture.create_from_image(lookup))
	material.set_shader_parameter("sf_sleeve_moves",texture)
	print("SF3D_SLEEVE_CONTACTS ",contacts.size())

# //#GPT: Share compression only at closing contacts, after shoulder motion.
# Keep the sleeve correction bounded when the plate leaves too little room.
func update(driver) -> void:
	if not material or contacts.is_empty(): return
	var span: float = driver.grid.span
	var local: Basis = (sleeve.global_transform.affine_inverse()*driver.rig.global_transform).basis
	for k in contacts.size():
		var i: int = contacts[k][0]
		var normal := Vector3.ZERO
		for axis in contacts[k][1]: normal+=driver.poses[axis[0]].basis*axis[1]
		normal=normal.normalized()
		var delta: Vector3 = driver.anchors[i]+driver.moves[i]-driver.point(driver.grid.samples[i][1])
		var gap := normal.dot(delta)/span
		var lateral := delta.slide(normal).length()/span
		var depth := clampf(.036-gap,0.0,.042)*(1.0-smoothstep(.06,.17,lateral))
		var push: Vector3 = local*(-normal*depth*span*.78)
		field.set_pixel((k+1)%256,(k+1)/256,Color(push.x,push.y,push.z))
	texture.update(field)
	material.set_shader_parameter("sf_sleeve_on",true)

# //#GPT: The edge of a short sleeve must not inherit unrelated amounts of
# elbow bend from nearby skin triangles. Preserve the combined influence and
# the authored weights on the torso, long sleeves and separate trim.
static func cuffs(mi: MeshInstance3D, rig: Skeleton3D, mesh: Mesh) -> Mesh:
	if not mi.skin or not mesh is ArrayMesh: return mesh
	if mi.has_meta("sf3d_cuff_source") and mi.get_meta("sf3d_cuff_source")==mesh: return mi.get_meta("sf3d_cuff_out")
	var binds := {}
	for i in mi.skin.get_bind_count():
		var label := mi.skin.get_bind_name(i)
		var bone := rig.find_bone(label) if label!="" else mi.skin.get_bind_bone(i)
		if bone>=0: binds[bone]=i
	var arms := []
	for side in ["left","right"]:
		var a := E._bone_named(rig,side+"arm")
		var b := E._bone_named(rig,side+"forearm")
		if not binds.has(a) or not binds.has(b): continue
		var start := rig.get_bone_global_rest(a).origin
		var axis := rig.get_bone_global_rest(b).origin-start
		if axis.length_squared()>1e-10:
			arms.append([start,axis/axis.length_squared(),binds[a],binds[b]])
	if arms.is_empty(): return mesh
	var out := ArrayMesh.new()
	for i in mesh.get_blend_shape_count(): out.add_blend_shape(mesh.get_blend_shape_name(i))
	out.blend_shape_mode=mesh.blend_shape_mode
	var changed := 0
	for s in mesh.get_surface_count():
		var arrays := mesh.surface_get_arrays(s)
		var mat := mesh.surface_get_material(s)
		if mat and mat.resource_name.to_lower().ends_with("_mail") and arrays[Mesh.ARRAY_WEIGHTS]!=null:
			var v: PackedVector3Array = E._relative(rig,mi)*arrays[Mesh.ARRAY_VERTEX]
			var bones: PackedInt32Array = arrays[Mesh.ARRAY_BONES]
			var weights: PackedFloat32Array = arrays[Mesh.ARRAY_WEIGHTS]
			var stride := weights.size()/v.size()
			for arm in arms:
				var origin: Vector3 = arm[0]
				var axis: Vector3 = arm[1]
				for i in v.size():
					var t := (v[i]-origin).dot(axis)
					if t<.44 or t>1.40: continue
					var a := -1
					var b := -1
					for j in range(i*stride,(i+1)*stride):
						if bones[j]==arm[2]: a=j
						elif bones[j]==arm[3]: b=j
					if a<0 or b<0: continue
					var total := weights[a]+weights[b]
					if total<.90: continue
					var fade := smoothstep(.44,.67,t)*(1.0-smoothstep(1.11,1.40,t))
					weights[b]=lerpf(weights[b],total*smoothstep(.50,1.51,t),.86*fade)
					weights[a]=total-weights[b]
					changed+=1
			arrays[Mesh.ARRAY_WEIGHTS]=weights
		out.add_surface_from_arrays(mesh.surface_get_primitive_type(s),arrays,mesh.surface_get_blend_shape_arrays(s),{},mesh.surface_get_format(s)&Mesh.ARRAY_FLAG_USE_8_BONE_WEIGHTS)
		out.surface_set_material(s,mat)
	if changed==0: return mesh
	mi.set_meta("sf3d_cuff_source",mesh)
	mi.set_meta("sf3d_cuff_out",out)
	print("SF3D_CUFF ",changed)
	return out

# //#GPT: Roll the upper sleeve back along the humerus where the bracer
# actually approaches it. Measure the worn bracer in its own forearm frame.
const FOLD = """
uniform vec4 sf_cuff_start[2];
uniform vec4 sf_cuff_end[2];
uniform vec4 sf_cuff_arm[2];
uniform vec2 sf_strap_mid;
uniform vec4 sf_strap_face[2];
uniform sampler2D sf_sleeve_mask : filter_nearest, repeat_disable;
uniform vec2 sf_arm_side;
void fold_cuff(inout vec3 p,int id) {
	for(int k=0;k<2;k++){
		vec4 a=sf_cuff_start[k], b=sf_cuff_end[k], shoulder=sf_cuff_arm[k];
		if(a.w<=0.0) continue;
		vec3 axis=b.xyz-a.xyz;
		float axial=dot(p-a.xyz,axis)/max(1e-10,dot(axis,axis));
		float t=clamp(axial,0.0,1.0);
		vec3 from_guard=p-(a.xyz+axis*t);
		float gap=length(from_guard)/a.w;
		vec3 dir=normalize(shoulder.xyz-a.xyz);
		float along=dot(p-shoulder.xyz,-dir)/shoulder.w;
		float root=smoothstep(.22,.62,along)*(1.0-smoothstep(1.0,1.22,along));
		// Beyond a deep bend, the guard sits alongside the upper arm.
		// Retracting lengthwise there would push the cuff into the straps.
		float bend=dot(dir,normalize(axis));
		float flex=smoothstep(-.8,.15,bend)*(1.0-smoothstep(.31,.56,bend));
		float touch=1.0-smoothstep(.72,1.22,gap);
		p+=dir*(.40*a.w*root*flex*touch);
		// At deep flexion compress the inner fold toward the upper arm
		// only across the measured strap span. Keep the elbow crease free.
		vec3 radial=p-shoulder.xyz+dir*(along*shoulder.w);
		float side=length(radial);
		float zone=1.0-smoothstep(b.w,b.w+.14,abs(t-sf_strap_mid[k]));
		float fold=smoothstep(.33,.57,bend)*zone*smoothstep(.28,.65,along);
		float room=max(0.0,side-.16*shoulder.w);
		float edge_contact=1.0-smoothstep(.86,1.34,gap);
		if (b.w>0.0 && side>.00001)
			p-=radial/side*(min(.19*a.w,.56*room)*fold*edge_contact);
		// //#GPT: Keep compressed mail outside the fitted strap support plane.
		vec4 face=sf_strap_face[k];
		if(face.w>0.0 && b.w>0.0){
			float span=1.0-smoothstep(b.w+.15,b.w+.40,abs(axial-sf_strap_mid[k]));
			float depth=dot(p-a.xyz,face.xyz);
			float front=smoothstep(-.85,-.16,depth/a.w);
			float contact=1.0-smoothstep(1.28,1.66,gap);
			float sleeve_zone=1.0-smoothstep(.64,.90,side/shoulder.w);
			vec2 sides=texelFetch(sf_sleeve_mask,ivec2(id%256,id/256),0).rg;
			float local_mask=mix(sides.r,sides.g,sf_arm_side[k]);
			float weight=local_mask*sleeve_zone*smoothstep(-.25,.05,bend)*front*contact*span;
			p+=face.xyz*(weight*clamp(face.w-depth,0.0,1.24*a.w));
		}
	}
}
"""
var guards := []

# //#GPT: Use only strap surfaces on the same side as the measured guard.
func bind_guards(node,parts: Array) -> void:
	for side in ["left","right"]:
		var rig: Skeleton3D = node.rig
		var arm := E._bone_named(rig,side+"arm")
		var elbow := E._bone_named(rig,side+"forearm")
		var wrist := E._bone_named(rig,side+"hand")
		if mini(arm,mini(elbow,wrist))<0: continue
		var start := rig.get_bone_global_rest(elbow).origin
		var line := rig.get_bone_global_rest(wrist).origin-start
		if line.length_squared()<1e-9: continue
		for other in parts:
			if other.get_meta("sf3d_kind")!="bracer" or other.get_meta("sf3d_layer")<=node.part.get_meta("sf3d_layer"): continue
			var tr := E._relative(rig,other)
			var radii := PackedFloat32Array()
			var low := INF
			var high := -INF
			var offsets := PackedVector3Array()
			var first := INF
			var last := -INF
			for s in other.mesh.get_surface_count():
				var mat: Material = other.mesh.surface_get_material(s)
				var strap := mat!=null and mat.resource_name.to_lower().get_slice(".",0).ends_with("_strap")
				for vertex in other.mesh.surface_get_arrays(s)[Mesh.ARRAY_VERTEX]:
					var p: Vector3 = tr*vertex-start
					var t := p.dot(line)/line.length_squared()
					var r := (p-t*line).length()
					if t<-.15 or t>1.12 or r>line.length()*.58: continue
					low=minf(low,t)
					high=maxf(high,t)
					radii.append(r)
					if strap:
						offsets.append(p-t*line)
						first=minf(first,t)
						last=maxf(last,t)
			if high-low<.15: continue
			radii.sort()
			var mid := (first+last-low*2)*.5/(high-low) if last>first else 0.0
			var half_span := (last-first)*.5/(high-low) if last>first else 0.0
			var normal := Vector3.ZERO
			for r in offsets: normal+=r
			var reach := 0.0
			if normal.length()>offsets.size()*radii[-1]*.25:
				normal=normal.normalized()
				for r in offsets: reach=maxf(reach,r.dot(normal))
			var local := rig.get_bone_global_rest(elbow).basis.inverse()*normal
			guards.append([other,arm,elbow,wrist,low,high,radii[int(radii.size()*.8)],mid,half_span,local,reach,0 if side=="left" else 1])
	bind_sleeve_mask(node)

# //#GPT: The forearm can pass the ribs. Restrict its support plane to
# the corresponding sleeve by projecting rest vertices onto the upper arm.
func bind_sleeve_mask(node) -> void:
	if guards.is_empty() or not node.part.mesh: return
	var rig: Skeleton3D = node.rig
	for s in node.part.mesh.get_surface_count():
		var sm = node.part.get_surface_override_material(s)
		if not sm in node.mail_materials: continue
		var v: PackedVector3Array = E._relative(rig,node.part)*node.part.mesh.surface_get_arrays(s)[Mesh.ARRAY_VERTEX]
		var img := Image.create_empty(256,ceili(v.size()/256.0),false,Image.FORMAT_RG8)
		for g in guards:
			var origin := rig.get_bone_global_rest(g[1]).origin
			var axis := rig.get_bone_global_rest(g[2]).origin-origin
			if axis.length_squared()<1e-9: continue
			for i in v.size():
				var offset := v[i]-origin
				var t := axis.dot(offset)/axis.length_squared()
				if t<.15 or t>1.45: continue
				var dist := (offset-t*axis).length()/axis.length()
				var w := smoothstep(.15,.43,t)*(1.0-smoothstep(.48,.75,dist))
				if w>0.0:
					img.set_pixel(i%256,i>>8,Color(w,0,0) if g[11]==0 else Color(0,w,0))
		sm.set_shader_parameter("sf_sleeve_mask",ImageTexture.create_from_image(img))

# //#GPT: Update the fold with the visible forearm, including layer toggles.
func drive_guards(node,tr: Transform3D) -> void:
	var arm_side := Vector2.ZERO
	var faces := PackedVector4Array()
	faces.resize(2)
	var mid := Vector2.ZERO
	var a := PackedVector4Array()
	var b := PackedVector4Array()
	var c := PackedVector4Array()
	a.resize(2)
	b.resize(2)
	c.resize(2)
	var k := 0
	for g in guards:
		if not is_instance_valid(g[0]) or not g[0].visible or k>=2: continue
		var arm: Vector3 = tr*node.rig.get_bone_global_pose(g[1]).origin
		var elbow: Vector3 = tr*node.rig.get_bone_global_pose(g[2]).origin
		var wrist: Vector3 = tr*node.rig.get_bone_global_pose(g[3]).origin
		var start := elbow.lerp(wrist,g[4])
		var end := elbow.lerp(wrist,g[5])
		a[k]=Vector4(start.x,start.y,start.z,g[6]*tr.basis.get_scale().abs().x)
		arm_side[k]=g[11]
		mid[k]=g[7]
		var normal: Vector3 = (tr.basis*node.rig.get_bone_global_pose(g[2]).basis*g[9]).normalized()
		faces[k]=Vector4(normal.x,normal.y,normal.z,g[10]*tr.basis.get_scale().abs().x*1.12)
		b[k]=Vector4(end.x,end.y,end.z,g[8])
		c[k]=Vector4(arm.x,arm.y,arm.z,maxf(arm.distance_to(elbow),.00001))
		k+=1
	for sm in node.mail_materials:
		sm.set_shader_parameter("sf_cuff_start",a)
		sm.set_shader_parameter("sf_cuff_end",b)
		sm.set_shader_parameter("sf_cuff_arm",c)
		sm.set_shader_parameter("sf_strap_mid",mid)
		sm.set_shader_parameter("sf_arm_side",arm_side)
		sm.set_shader_parameter("sf_strap_face",faces)
