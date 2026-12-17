extends RefCounted
const E = preload("res://sf3d_equip.gd")
## Compress only the inner cloth along the worn upper arm and thigh shells.
const PATCH = """
uniform vec4 sleeve_start[4];
uniform vec4 sleeve_end[4];
void seat_cloth(inout vec3 p) {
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
		vec3 shift=radial*load*b.w;
		if(dot(shift,shift)>dot(correction,correction)) correction=shift;
	}
	p-=correction;
}
"""
var spans := []

# //#GPT: Use the actual extent of each higher layer, including separate left and right meshes.
func bind(node, parts: Array, kind: String) -> void:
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
				if not mi.visibility_changed.is_connected(node.update_pose): mi.visibility_changed.connect(node.update_pose)
			if not shells.is_empty(): spans.append([id,end,radius,shells,spec[0]=="rerebrace"])

# //#GPT: Derive current axes from the skeleton and clear the correction when a shell is hidden.
func drive(node, tr: Transform3D, scale: float) -> void:
	var a := PackedVector4Array()
	var b := PackedVector4Array()
	a.resize(4)
	b.resize(4)
	for i in spans.size():
		var pair: Array = spans[i]
		var start: Vector3 = tr*node.rig.get_bone_global_pose(pair[0]).origin
		var end: Vector3 = tr*node.rig.get_bone_global_pose(pair[1]).origin
		for shell in pair[3]:
			if not is_instance_valid(shell[0]) or not shell[0].visible or shell[2]<=shell[1]: continue
			var p := start.lerp(end,shell[1])
			var q := start.lerp(end,shell[2])
			a[i]=Vector4(p.x,p.y,p.z,pair[2]*scale)
			b[i]=Vector4(q.x,q.y,q.z,0.16 if pair[4] else 0.105)
			break
	for mat in node.surfaces:
		mat.set_shader_parameter("sleeve_start",a)
		mat.set_shader_parameter("sleeve_end",b)
