extends RefCounted
const Actor=preload("res://actor.gd")
var path:=ProjectSettings.globalize_path("res://user_checks/")
func folder() -> void:
	DirAccess.make_dir_recursive_absolute(path)

func snap(lab:Node,file:String) -> void:
	await RenderingServer.frame_post_draw
	var img:=lab.get_viewport().get_texture().get_image()
	assert(img.save_jpg(path+file+".jpg",.95)==OK)

# //#GPT: verify controls against the same actor used by the interactive scene.
func check(lab:Node) -> void:
	folder()
	await lab.get_tree().process_frame
	await snap(lab,"controls")
	var a=lab.actor
	var ui=lab.panel
	var count:=0
	for k in range(2):
		lab.set_branch(k)
		for clip in range(7):
			lab.motion(clip)
			lab.seek(.375)
			for i in range(21):
				lab.set_amount(i/20.)
				assert(is_equal_approx(a.phase,.375))
				assert(is_equal_approx(ui.morph.value,i/20.))
				assert(a.materials[0].get_shader_parameter("gain").is_finite())
				count+=1
			await RenderingServer.frame_post_draw
	for bits in range(32):
		lab.outfit(bits)
		for e in a.elements:
			if e.slot!="body":
				assert(e.piece.visible==((bits&int(a.SLOTS[e.slot]))!=0))
		if bits%5==0:await RenderingServer.frame_post_draw
	lab.motion(1)
	lab.seek(.31)
	lab.set_amount(.5)
	lab.toggle_auto()
	lab._process(.05)
	assert(is_equal_approx(a.phase,.31) and a.amount>.5)
	lab.toggle_pause()
	lab._process(.05)
	assert(a.phase>.31)
	print("UI PASS ",count," poses, 32 outfits")

# //#GPT: capture both paths on the same timeline using real Godot viewport frames.
func run(lab:Node) -> void:
	folder()
	var second:=Actor.new()
	lab.add_child(second)
	second.setup()
	var actors:=[lab.actor,second]
	var text:Dictionary=JSON.parse_string(FileAccess.get_file_as_string("res://ui.json"))
	var canvas:=CanvasLayer.new()
	lab.add_child(canvas)
	var labels:=[]
	for i in 2:
		actors[i].branch=i
		actors[i].position.x=(i*2-1)*1.2
		var title:=Label.new()
		title.position=Vector2(i*660+28,16)
		title.add_theme_font_size_override("font_size",22)
		title.add_theme_color_override("font_color",Color("#ffb166"))
		canvas.add_child(title)
		labels.append(title)
	var rule:=ColorRect.new()
	rule.size=Vector2(2,820)
	rule.position.x=659
	rule.color=Color("#35485e")
	canvas.add_child(rule)
	var line:=ColorRect.new()
	line.position=Vector2(0,814)
	line.color=Color("#ff973a")
	canvas.add_child(line)
	var stage=lab.stage
	stage.yaw=0.
	stage.zoom=2.95
	stage.lift=.1
	stage.refresh()
	var movie:bool="--movie" in OS.get_cmdline_user_args()
	var steps:=80 if movie else 5
	var index:=0
	for clip in (4 if movie else 7):
		for step in steps:
			var u:=float(step)/steps
			var t:=.5-.5*cos(PI*(clip+u)) if movie else step*.25
			var angle:float=[.25+.75*u,1.1-.87*u,-.52+1.1*u,.1+1.15*u][clip] if movie else [.55,1.14,-.6,.65,.45,-.4,.74][clip]
			var f:float=fposmod(u*[3,4,2,1][clip],1.) if movie else [.33,.32,.32,.5,.5,.5,0.][clip]
			line.size=Vector2(1320*t,6)
			for i in 2:
				var a=actors[i]
				a.rotation.y=angle
				a.amount=t
				a.clip=clip
				a.phase=f
				a.sample_pose()
				labels[i].text=(text.giant if i==0 else text.long)+"    /    "+text[a.meta.clips[clip]]+"    /    "+str(roundi(100*t))+"%"
			await lab.get_tree().process_frame
			await snap(lab,("film_" if movie else "check_")+str(index).pad_zeros(3))
			index+=1
	print("CAPTURE ",index)
