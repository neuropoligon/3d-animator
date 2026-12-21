extends Node3D
## Runtime player for the SF3D three-anchor evolution package.
const SLOTS = {"body":0,"shirt":1,"plate":2,"pants":4,"cuff":8,"shoe":16}
const SHADER = preload("res://actor.gdshader")
const ROOT = "res://models/"
var meta: Dictionary
var elements: Array[Dictionary] = []
var maps: Dictionary = {}
var materials: Array[ShaderMaterial] = []
var outfit := 31
var branch := 0
var amount := 0.0
var clip := 1
var phase := 0.0
var clay := false
var frames := 128
var heights:PackedFloat32Array

func _raw(file:String, w:int, h:int) -> ImageTexture:
	var buffer:=FileAccess.get_file_as_bytes(ROOT+file+".f32")
	assert(buffer.size()==w*h*16)
	return ImageTexture.create_from_image(Image.create_from_data(w,h,false,Image.FORMAT_RGBAF,buffer))

func _albedo(file:String) -> ImageTexture:
	if not maps.has(file):
		var img:=Image.new()
		if file.is_empty():
			img=Image.create(2,2,false,Image.FORMAT_RGBA8)
			img.fill(Color.WHITE)
		else:
			var bytes:=FileAccess.get_file_as_bytes(ROOT+file)
			var err:=img.load_png_from_buffer(bytes) if file.ends_with(".png") else img.load_jpg_from_buffer(bytes)
			if err!=OK:
				push_error(file)
			img.generate_mipmaps()
		maps[file]=ImageTexture.create_from_image(img)
	return maps[file]

# //#GPT: one surface per primitive, combine coverage indices only on costume changes.
func setup() -> void:
	meta=JSON.parse_string(FileAccess.get_file_as_string(ROOT+"index.json"))
	frames=int(meta.frames)
	heights=FileAccess.get_file_as_bytes(ROOT+"floor.f32").to_float32_array()
	var rows:int=(meta.clips.size()-1)*(frames+1)+1
	var sizes:=Vector2i(meta.sizes[0],meta.sizes[1])
	var shapes:=_raw("shapes",4000,int(meta.rows))
	var poses:=_raw("poses",825,rows)
	var repairs:=_raw("delta",3*(sizes.x+sizes.y),rows)
	for part in meta.parts:
		var file:=FileAccess.open(ROOT+part.file,FileAccess.READ)
		var count:=int(part.count)
		var arrays:=[]
		arrays.resize(Mesh.ARRAY_MAX)
		arrays[Mesh.ARRAY_VERTEX]=file.get_buffer(count*12).to_vector3_array()
		arrays[Mesh.ARRAY_TEX_UV]=file.get_buffer(count*8).to_vector2_array()
		var addresses:=PackedVector2Array()
		for i in count:
			var id:=i+int(part.offset)
			addresses.append(Vector2(id%200,floori(id/200.0)))
		arrays[Mesh.ARRAY_TEX_UV2]=addresses
		var layers:={}
		for pair in part.layers:
			layers[int(pair[0])]=file.get_buffer(int(pair[1])*4).to_int32_array()
		var mat:=ShaderMaterial.new()
		mat.shader=SHADER
		mat.set_shader_parameter("shapes",shapes)
		mat.set_shader_parameter("poses",poses)
		mat.set_shader_parameter("repairs",repairs)
		mat.set_shader_parameter("widths",sizes)
		mat.set_shader_parameter("albedo_map",_albedo(part.texture))
		mat.set_shader_parameter("tint",Vector3(part.tint[0],part.tint[1],part.tint[2]))
		mat.set_shader_parameter("rough",.62 if part.slot in ["cuff","plate"] else .86)
		materials.append(mat)
		var piece:=MeshInstance3D.new()
		piece.name=part.slot+"_"+str(elements.size())
		piece.material_override=mat
		piece.custom_aabb=AABB(Vector3(-2,-1,-2),Vector3(4,4,4))
		add_child(piece)
		elements.append({"piece":piece,"slot":part.slot,"arrays":arrays,"layers":layers,"shown":-1})
	wear(outfit)
	sample_pose()

func wear(bits:int) -> void:
	outfit=bits
	for mat in materials:mat.set_shader_parameter("plated",(outfit&2)!=0)
	for e in elements:
		var piece:MeshInstance3D=e.piece
		piece.visible=e.slot=="body" or (int(SLOTS[e.slot])&bits)!=0
		if not piece.visible:
			continue
		if e.shown==bits:continue
		var indices:=PackedInt32Array()
		var shown:=0
		for mask in e.layers:
			if (int(mask)&bits)==0:
				indices.append_array(e.layers[mask])
				shown+=e.layers[mask].size()
		if shown==0:
			piece.visible=false
			continue
		e.shown=bits
		e.arrays[Mesh.ARRAY_INDEX]=indices
		var mesh:=ArrayMesh.new()
		mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES,e.arrays)
		piece.mesh=mesh

# //#GPT: interpolate the footwear correction across the phase and the morph slider.
func floor_height(row:float) -> float:
	var stride:=(int(meta.clips.size())-1)*(frames+1)+1
	var idx:=mini(int(amount*20.0),19)
	var at:=(branch*21+idx)*stride+int(row)
	var start:=lerpf(heights[at],heights[at+stride],amount*20.0-idx)
	if int(row)==stride-1:return start
	var finish:=lerpf(heights[at+1],heights[at+stride+1],amount*20.0-idx)
	return lerpf(start,finish,row-int(row))

# //#GPT: apply sole clearance to the whole visual, keeping the node origin fixed.
func sample_pose() -> void:
	branch=clampi(branch,0,1)
	amount=clampf(amount,0,1)
	clip=clampi(clip,0,meta.clips.size()-1)
	phase=clampf(phase,0,1)
	var u:=2.0*amount-1.0
	var a:=absf(u)
	var b:=a if a>=0.2 else a*a*(10.0-25.0*a)
	var gain:=Vector3(.5*(b-u),1-b,.5*(u+b))
	var row:=float(clip*(frames+1))+(phase*frames if clip<meta.clips.size()-1 else 0.0)
	var lift:=floor_height(row) if (outfit&16)!=0 else 0.0
	for mat in materials:
		mat.set_shader_parameter("lift",lift)
		mat.set_shader_parameter("branch",branch)
		mat.set_shader_parameter("time_row",row)
		mat.set_shader_parameter("gain",gain)
		mat.set_shader_parameter("relax",pow(sin(TAU*amount),2))
		mat.set_shader_parameter("clay",clay)
