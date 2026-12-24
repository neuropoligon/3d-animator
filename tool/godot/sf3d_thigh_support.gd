extends RefCounted
## A small set of supporting planes for each fitted thigh, expressed in pelvis coordinates.
const PATCH := """
uniform vec2 sf_thigh_mix;
uniform vec4 sf_thigh_planes[17];
float thigh_lift(vec3 p) {
    vec2 gap=vec2(10.);
    for(int i=0;i<17;i++){
        vec4 plane=sf_thigh_planes[i];
        gap=min(gap,plane.zw-vec2(dot(p.xz,plane.xy)+p.y));
    }
    gap+=vec2(.125);
    vec2 transition=clamp(vec2(.06)-gap,vec2(0.),vec2(.12));
    vec2 lift=max(vec2(0.),gap+transition*transition/.24)*sf_thigh_mix;
    return max(lift.x,lift.y);
}
"""
var points := {}
var previous := []
var blend := Vector2.ZERO
var planes := PackedVector4Array()

# //#GPT: Use a fixed, deterministic set of directions for mirrored and split UV seams.
func _init() -> void:
	planes.append(Vector4.ZERO)
	for slope in [1.,2.]:
		for v in [Vector2.RIGHT,Vector2.LEFT,Vector2.DOWN,Vector2.UP,Vector2(.72,.72),Vector2(.72,-.72),Vector2(-.72,.72),Vector2(-.72,-.72)]:
			planes.append(Vector4(v.x*slope,v.y*slope,0.,0.))

# //#GPT: Sample the upper shell once, excluding articulated and independently animated panels.
func register(mi:MeshInstance3D,origin:Vector3,span:float) -> void:
	if mi.has_meta("sf3d_panel_pose") or mi.mesh.get_blend_shape_count()>0:return
	var verts:=PackedVector3Array()
	for s in mi.mesh.get_surface_count():
		var a:=mi.mesh.surface_get_arrays(s)
		if a[Mesh.ARRAY_WEIGHTS]==null:return
		for p in a[Mesh.ARRAY_VERTEX]:
			var q:Vector3=(p-origin)/span
			if q.y> -1.42:verts.append(q)
	if verts.size()<8:return
	var keep:={}
	for x in range(-2,3):
		for y in range(-1,3):
			for z in range(-2,3):
				var dir:=Vector3(x,y,z)
				if dir.is_zero_approx():continue
				var best:=-INF
				var sample:=Vector3.ZERO
				for p in verts:
					var d:=p.dot(dir)
					if d>best:
						best=d
						sample=p
				keep[sample]=true
	points[mi]=PackedVector3Array(keep.keys())

# //#GPT: Track rotation and side motion as well as flexion. Reuse the result on a paused pose.
func refresh(sk:Skeleton3D,bones:Array,rest:Array,frame:Transform3D,plates:Array,load:Vector3) -> bool:
	var poses:=[load]
	var local:=frame.affine_inverse()
	var bind:=Transform3D(Basis.IDENTITY.scaled(Vector3.ONE*frame.basis.x.length()),rest[0].origin)
	for entry in plates:
		var mi:MeshInstance3D=entry[0]
		if not is_instance_valid(mi) or not mi.is_visible_in_tree() or not points.has(mi):continue
		var side:int=entry[1]
		var j:=3+side*2
		var relative:Transform3D=local*sk.get_bone_global_pose(bones[j])*rest[j].affine_inverse()*bind
		poses.append([mi,side,relative])
	if previous==poses:return false
	previous=poses
	blend=Vector2.ZERO
	for i in planes.size():
		var p:=planes[i]
		planes[i]=Vector4(p.x,p.y,-100.,-100.)
	for k in range(1,poses.size()):
		var entry:Array=poses[k]
		var side:int=entry[1]
		var tr:Transform3D=entry[2]
		var angle:=tr.basis.orthonormalized().get_rotation_quaternion().get_angle()
		var gain:=smoothstep(1.,10.,rad_to_deg(minf(angle,TAU-angle)))
		blend[side]=maxf(gain,maxf(load.x,maxf(load.y,load.z)))
		var posed:PackedVector3Array=tr*points[entry[0]]
		for i in planes.size():
			var plane:=planes[i]
			var dir:=Vector3(plane.x,1.,plane.y)
			var peak:=plane[side+2]
			for v in posed:peak=maxf(peak,v.dot(dir))
			plane[side+2]=peak
			planes[i]=plane
	return true
