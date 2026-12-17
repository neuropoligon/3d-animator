extends RefCounted
## Low-resolution material points in skeleton space. Only the lookup is dense.
const E = preload("sf3d_equip.gd")
const WIDTH := 256
var span: float
var neck: Vector3
var rig: Skeleton3D
var samples := []
var lookup: ImageTexture

# //#GPT: Bin the actual fitted surfaces. Skip hidden triangles, trim, studs and the hood.
func collect(mi: MeshInstance3D, s: int, step: float, bins: Dictionary, points: PackedVector3Array) -> void:
	var a := mi.mesh.surface_get_arrays(s)
	if a[Mesh.ARRAY_WEIGHTS]==null or not mi.skin: return
	var v: PackedVector3Array = a[Mesh.ARRAY_VERTEX]
	var ids: PackedInt32Array = a[Mesh.ARRAY_BONES]
	var weights: PackedFloat32Array = a[Mesh.ARRAY_WEIGHTS]
	var stride := weights.size()/v.size()
	var used := PackedByteArray()
	used.resize(v.size())
	if a[Mesh.ARRAY_INDEX]==null: used.fill(1)
	else:
		for i in a[Mesh.ARRAY_INDEX]: used[i]=1
	var joints := PackedInt32Array()
	for i in mi.skin.get_bind_count():
		var label := mi.skin.get_bind_name(i)
		joints.append(rig.find_bone(label) if label!="" else mi.skin.get_bind_bone(i))
	var tr := E._relative(rig,mi)
	for i in v.size():
		var p := tr*v[i]
		points.append(p)
		var d := (p-neck)/span
		if not used[i] or d.y>.28 or d.y<-.65 or absf(d.x)>.95 or absf(d.z)>.85: continue
		var cell := Vector3i((p/step).round())
		if not bins.has(cell): bins[cell]=[]
		bins[cell].append([p,mi,v[i],ids,weights,i*stride,stride,joints])

# //#GPT: Merge weighted local positions per bone. This matches linear skinning
# of the averaged sample, even across a UV seam or a change of bind indices.
func anchor(group: Array, center: Vector3, radius: float) -> Array:
	var links := {}
	var total := 0.0
	for entry in group:
		var factor := exp(-entry[0].distance_squared_to(center)/(radius*radius))
		var mi: MeshInstance3D = entry[1]
		for k in range(entry[5],entry[5]+entry[6]):
			var weight: float = entry[4][k]*factor
			if weight<=0.000001: continue
			var bind: int = entry[3][k]
			var id: int = entry[7][bind]
			if id<0 or id>=rig.get_bone_count(): continue
			var p: Vector3 = mi.skin.get_bind_pose(bind)*entry[2]
			if not links.has(id): links[id]=[id,Vector3.ZERO,0.0]
			links[id][1]+=p*weight
			links[id][2]+=weight
			total+=weight
	if total<1e-8: return []
	for link in links.values():
		link[1]/=total
		link[2]/=total
	return links.values()

# //#GPT: Measure support and cap independently. A missing layer never attracts the cloth.
func closest(bins: Dictionary, center: Vector3, step: float) -> Array:
	var cell := Vector3i((center/step).round())
	var hits := []
	var distances := PackedFloat32Array()
	distances.resize(12)
	distances.fill(step*step)
	for a in range(-1,2):
		for b in range(-1,2):
			for c in range(-1,2):
				for e in bins.get(cell+Vector3i(a,b,c),[]):
					var d: float = center.distance_squared_to(e[0])
					if d>=distances[11]: continue
					var k := mini(11,hits.size())
					if hits.size()<12: hits.append(e)
					while k>0 and d<distances[k-1]:
						hits[k]=hits[k-1]
						distances[k]=distances[k-1]
						k-=1
					hits[k]=e
					distances[k]=d
	var gap := sqrt(distances[0])
	return [anchor(hits,center,maxf(span*.065,gap)),gap,hits[0][1] if hits else null]

# //#GPT: Sample each shoulder at rest. Adjacent triangles share the eight
# nearest material points so holes and independent metal parts stay intact.
func build(mi: MeshInstance3D, surface: int, layers: Array) -> bool:
	var cloth := {}
	var base := {}
	var seam := {}
	var caps := {}
	var vertices := PackedVector3Array()
	var step := span*.082
	var reach := span*.22
	collect(mi,surface,step,cloth,vertices)
	if cloth.is_empty(): return false
	for layer in layers:
		var cap: bool = layer.get_meta("sf3d_kind")=="pauldron"
		for s in layer.mesh.get_surface_count():
			var mat: Material = layer.mesh.surface_get_material(s)
			if not mat: continue
			var label := mat.resource_name.to_lower()
			if not label.ends_with("_plate") and not label.ends_with("_mail"): continue
			collect(layer,s,reach,caps if cap else base,PackedVector3Array())
	# //#GPT: Preserve already seated rings at the rear seam. Dense shell
	# vertices can be closer to the backing than their averaged grid point.
	var radius := span*.048
	for entries in base.values():
		for entry in entries:
			var cell := Vector3i((entry[0]/radius).round())
			if not seam.has(cell): seam[cell]=PackedVector3Array()
			seam[cell].append(entry[0])
	var centers := PackedVector3Array()
	for group in cloth.values():
		var center := Vector3.ZERO
		for e in group: center+=e[0]
		center/=group.size()
		var p := (center-neck)/span
		var radial := Vector2(p.x,p.z).length()
		if radial<.115 or p.y>.19: continue
		var coat := anchor(group,center,step)
		if coat.is_empty(): continue
		var support := closest(base,center,reach)
		# //#GPT: Search from the lining side of the rear arch. This prefers
		# the inner shell over the decorative ridges of the outer shell.
		var back := smoothstep(.10,.30,-p.z)
		var inset := Vector3(0,-.045,.04)*span*back
		var plate := closest(caps,center+inset,reach)
		var cut := back*smoothstep(.04,.31,-p.y)*(1.0-smoothstep(.40,.67,absf(p.x)))
		var pinned := smoothstep(.16,.36,radial)*(1.0-smoothstep(.04,.18,p.y))
		var free := smoothstep(.31,.60,radial)*smoothstep(.06,.32,-p.y)
		var shoulder := smoothstep(.14,.32,absf(p.x))*smoothstep(-.32,-.17,p.y)
		samples.append([coat,support[0],plate[0],plate[2],pinned,free,shoulder,support[1],plate[1],p,cut])
		centers.append(center)
	if centers.size()<6 or centers.size()>2048: return false
	# Link adjacent mantle cells for the tension pass. Leave opposite folds apart.
	for i in centers.size():
		var neighbours := PackedInt32Array()
		for j in i:
			if centers[i].distance_squared_to(centers[j])<step*step*2.15:
				neighbours.append(j)
		samples[i].insert(10,neighbours)
	var image := Image.create_empty(WIDTH,2*ceili(float(vertices.size())/WIDTH),false,Image.FORMAT_RGBAF)
	var best := PackedFloat32Array()
	var ids := PackedInt32Array()
	best.resize(9)
	ids.resize(9)
	for i in vertices.size():
		var p := vertices[i]
		var q := (p-neck)/span
		if q.y>=.18: continue
		best.fill(step*step*4.0)
		ids.fill(0)
		for k in centers.size():
			var d := p.distance_squared_to(centers[k])
			if d>=best[8]: continue
			var j := 8
			while j>0 and d<best[j-1]:
				best[j]=best[j-1]
				ids[j]=ids[j-1]
				j-=1
			best[j]=d
			ids[j]=k+1
		# Fade to zero at the next neighbour. Switching indices at cell
		# boundaries must not produce sharp folds in a dense mail texture.
		var total := 0.0
		for j in 8:
			var x := maxf(0.0,1.0-best[j]/maxf(best[8],1e-14))
			best[j]=x*x
			total+=best[j]
		var limit := (1.0-smoothstep(.04,.18,q.y))*smoothstep(.16,.33,Vector2(q.x,q.z).length())
		if q.z<-.15 and q.y<-.12 and not seam.is_empty():
			var cell := Vector3i((p/radius).round())
			var near := radius*radius
			for dx in range(-1,2):
				for dy in range(-1,2):
					for dz in range(-1,2):
						for v in seam.get(cell+Vector3i(dx,dy,dz),[]):
							near=minf(near,p.distance_squared_to(v))
			var guard := smoothstep(.15,.26,-q.z)*smoothstep(.12,.25,-q.y)
			limit*=lerpf(1.0,smoothstep(.011,.046,sqrt(near)/span),guard)
		for j in 8:
			best[j]=ids[j]+best[j]*(.5*limit/maxf(.25,total))
		image.set_pixel(i%WIDTH,2*(i/WIDTH),Color(best[0],best[1],best[2],best[3]))
		image.set_pixel(i%WIDTH,2*(i/WIDTH)+1,Color(best[4],best[5],best[6],best[7]))
	lookup=ImageTexture.create_from_image(image)
	return true
