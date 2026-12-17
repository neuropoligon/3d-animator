extends RefCounted
## A small ring of posed samples, shared by leather and attachments.
const E = preload("res://sf3d_equip.gd")
const N := 32
const PATCH = """
uniform vec3 band_offsets[32];
uniform bool soft_waist;
void fit_band(inout vec3 p,vec2 band_uv) {
	if (band_uv.y < 0.5) return;
	float a = fract(band_uv.x)*32.0;
	int i = int(floor(a));
	// On unplated mail do not add the whole ring lift to the rigid fastening.
	float weight = 1.0;
	if (soft_waist && buckle_axis.w > 0.0 && band_uv.y < 1.1)
		weight = smoothstep(1.0,3.0,length(p-buckle_centre.xyz)/buckle_axis.w);
	p += weight*mix(band_offsets[i],band_offsets[(i+1)%32],fract(a));
}
"""
var pouch := preload("res://sf3d_pouch.gd").new()
var sections := {}
var joints := {}
var mm := 0.0
var offsets := PackedVector3Array()

# //#GPT: Precompute bind-space points once per outfit. No mesh walks while playing.
func bind_point(driver, mi, a, i, v: Vector3) -> Array:
	var links: Array = driver.binding(mi,a,i)
	for link in links:
		joints[link[0]] = Transform3D.IDENTITY
		link[1] = link[1]*v
	return links

func posed(links: Array) -> Vector3:
	var p := Vector3.ZERO
	for link in links:
		p += (joints[link[0]]*link[1])*link[2]
	return p

# //#GPT: Exclude unsupported layers, hanging accessories and the rigid buckle itself.
func prepare(driver) -> void:
	pouch.anchors.clear()
	pouch.pivots.clear()
	sections.clear()
	joints.clear()
	offsets.resize(N)
	offsets.fill(Vector3.ZERO)
	var belt: MeshInstance3D = driver.belt
	if not belt.get_meta("sf3d_band_tags",false): return
	var ax := E._torso_axis(driver.rig)
	if ax.is_empty(): return
	mm = ax.mm
	var samples := {}
	var mounts := {}
	for s in belt.mesh.get_surface_count():
		var a := belt.mesh.surface_get_arrays(s)
		if a[Mesh.ARRAY_TEX_UV2] == null: continue
		var uv: PackedVector2Array = a[Mesh.ARRAY_TEX_UV2]
		var verts: PackedVector3Array = a[Mesh.ARRAY_VERTEX]
		for i in uv.size():
			var k := posmod(roundi(uv[i].x*N),N)
			if uv[i].y > 1.5:
				if not mounts.has(k): mounts[k] = {"centre":Vector3.ZERO,"count":0,"phase":uv[i].x}
				mounts[k].centre += verts[i]
				mounts[k].count += 1
			elif uv[i].y > 0.5:
				if not samples.has(k): samples[k] = []
				var c := E._cyl(ax,belt.transform*verts[i])
				samples[k].append([c,a,i,verts[i],uv[i].x,uv[i].y>1.1])
	pouch.prepare(driver,samples,mounts,ax)
	for k in samples:
		var low := INF
		var high := -INF
		var radius := INF
		var inside := []
		for row in samples[k]:
			low = minf(low,row[0].x)
			high = maxf(high,row[0].x)
			if row[0].z < radius:
				radius = row[0].z
				inside = row
		if high-low < 2*mm: continue
		var links: Array = driver.binding(belt,inside[1],inside[2])
		if links.is_empty(): continue
		var normal: Vector3 = ax.p1*cos(inside[0].y)+ax.p2*sin(inside[0].y)
		var rot := Basis(ax.u.cross(normal),ax.u,normal)
		var frame := Transform3D(rot,ax.a+ax.u*((low+high)*0.5)+normal*radius)
		frame = belt.transform.affine_inverse()*frame
		sections[k] = {"anchor":links,"frame":frame,
			"h":(high-low)*0.5,"w":radius*PI/N,"grid":{}}
	if sections.is_empty(): return
	var level := E._cinch_level(belt)
	var flexible := false
	var short_mail := false
	var long_mail := false
	for part in driver.rig.get_children():
		if not (part is MeshInstance3D and part.visible and part.skin and part.has_meta("sf3d_piece")): continue
		if part.get_meta("sf3d_kind","") not in ["cuirass","torso","hauberk","brayette","fauld","tassets","hips","trousers","tunic","vest","undercloth"]: continue
		if E._cinch_level(part) >= level: continue
		for s in part.mesh.get_surface_count():
			var mat: Material = part.mesh.surface_get_material(s)
			if not mat: continue
			var tag := mat.resource_name.to_lower().get_slice(".",0)
			if tag.ends_with("_detail"): continue
			var mail: bool = tag.ends_with("_mail") and part.mesh.get_surface_count()==1
			flexible = flexible or mail
			# Spread pressure at the free edge of a short shirt. A full hauberk
			# continues below the belt and needs the tighter curve on deep bends.
			var rim: bool = mail and part.get_meta("sf3d_kind","") in ["cuirass","torso"]
			short_mail = short_mail or rim
			var skirt: bool = mail and part.get_meta("sf3d_kind","")=="hauberk"
			long_mail = long_mail or skirt
			var a: Array = part.mesh.surface_get_arrays(s)
			var verts: PackedVector3Array = a[Mesh.ARRAY_VERTEX]
			for i in verts.size():
				var p: Vector3 = part.transform*verts[i]
				var c := E._cyl(ax,p)
				var k := posmod(roundi(c.y*N/TAU),N)
				if not sections.has(k): continue
				var sec: Dictionary = sections[k]
				var q: Vector3 = (belt.transform*sec.frame).affine_inverse()*p
				if absf(q.y)>sec.h*1.8 or absf(q.z)>42*mm: continue
				var cell := Vector2i(floori(q.y/sec.h*2),int(q.x>0))
				if sec.grid.has(cell) and sec.grid[cell][0] >= q.z: continue
				# Mail and plate edges share the buckle clearance. Keep soft lining closer.
				var allowance := 6.0 if tag.ends_with("_plate") or tag.ends_with("_mail") else 2.0
				sec.grid[cell] = [q.z,part,a,i,verts[i],10.0 if skirt else (8.0 if rim else allowance)]
	for sec in sections.values():
		var support := []
		for v in sec.grid.values():
			var links := bind_point(driver,v[1],v[2],v[3],v[4])
			if not links.is_empty(): support.append([v[1],links,v[5]])
		sec.erase("grid")
		sec.support = support
		sec.falloff = 0.16 if long_mail else (0.19 if short_mail else 0.35)
	for mat in driver.materials:
		mat.set_shader_parameter("soft_waist",flexible)
	print("SF3D_BAND sections ",sections.size()," pivots ",pouch.anchors.size())

# //#GPT: Measure gaps along the local outward normal. Keep neighbouring sectors continuous.
func drive(driver) -> void:
	if offsets.is_empty(): return
	offsets.fill(Vector3.ZERO)
	for id in joints:
		joints[id] = driver.rig.get_bone_global_pose(id)
	var lift := PackedFloat32Array()
	lift.resize(N)
	var inv := (driver.belt.transform as Transform3D).basis.inverse()
	for k in sections:
		var sec: Dictionary = sections[k]
		var frame: Transform3D = driver.pose(sec.anchor)*sec.frame
		if absf(frame.basis.determinant())<0.0001: continue
		var local := frame.affine_inverse()
		var need := 0.0
		for sample in sec.support:
			if not is_instance_valid(sample[0]) or not sample[0].visible: continue
			var q: Vector3 = local*posed(sample[1])
			var edge := maxf(absf(q.x)/sec.w,absf(q.y)/sec.h)
			if edge < 1.7:
				need = maxf(need,(q.z+sample[2]*mm)*(1.0-smoothstep(1.0,1.7,edge)))
		lift[k] = minf(need,24.0*mm)
		offsets[k] = inv*frame.basis.z.normalized()
	for k in sections:
		var amount := lift[k]
		for j in [-2,-1,1,2]:
			amount = maxf(amount,lift[posmod(k+j,N)]*(1.0-sections[k].falloff*abs(j)))
		offsets[k] *= amount
	pouch.drive(driver,offsets)
	for mat in driver.materials:
		mat.set_shader_parameter("band_offsets",offsets)

# //#GPT: The overlapping hem and shirt have different weights. Interpolate one
# set across the width of the belt instead of alternating between both skins.
static func mail_weights(ax: Dictionary, points: PackedVector3Array, band: PackedInt32Array, weights: Dictionary) -> void:
	var bins := []
	var counts := PackedInt32Array()
	counts.resize(N)
	for j in N: bins.append({})
	var phases := {}
	for k in band:
		if not weights.has(k): continue
		var phase := fposmod(E._cyl(ax,points[k]).y/TAU,1.0)*N
		var sector := roundi(phase)%N
		phases[k]=phase
		counts[sector]+=1
		var row: Array = weights[k]
		for i in row[0].size():
			var bone: String = row[0][i]
			bins[sector][bone]=bins[sector].get(bone,0.0)+row[1][i]
	for k in phases:
		var phase: float = phases[k]
		var mix := {}
		for j in range(floori(phase)-15,floori(phase)+17):
			var sector := posmod(j,N)
			if not counts[sector]: continue
			var factor := (1.28-smoothstep(0.0,10.0,absf(phase-j)))/counts[sector]
			for bone in bins[sector]:
				mix[bone]=mix.get(bone,0.0)+bins[sector][bone]*factor
		var ids := mix.keys()
		ids.sort_custom(func(a,b): return mix[a]>mix[b])
		var names := PackedStringArray()
		var values := PackedFloat32Array()
		var total := 0.0
		for i in mini(4,ids.size()):
			names.append(ids[i])
			values.append(mix[ids[i]])
			total+=mix[ids[i]]
		if total<=0.0: continue
		for i in values.size(): values[i]/=total
		weights[k]=[names,values]
