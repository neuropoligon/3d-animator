extends Node
const Actor=preload("res://actor.gd")
const Stage=preload("res://stage.gd")
const PanelUI=preload("res://panel.gd")
var actor:=Actor.new()
var stage:=Stage.new()
var panel:=PanelUI.new()
var playing:=true
var automatic:=false
var speed:=1.0
var clock:=0.0
var dragging:=false
var focus:="reset"

# //#GPT: reuse a single actor through the two morph paths.
func _ready() -> void:
	add_child(stage)
	stage.setup()
	add_child(actor)
	actor.setup()
	print("SF3D loaded ",actor.elements.size())
	var args:=OS.get_cmdline_user_args()
	if "--review" in args or "--movie" in args:
		panel.free()
		set_process(false)
		set_process_unhandled_input(false)
		await get_tree().process_frame
		await preload("res://review.gd").new().run(self)
		get_tree().quit()
		return
	add_child(panel)
	panel.setup(self)
	view("reset")
	actor.phase=.26
	actor.sample_pose()
	panel.update_time()
	if "--ui-test" in args:
		set_process(false)
		await preload("res://review.gd").new().check(self)
		get_tree().quit()

func _process(dt:float) -> void:
	if not playing and not automatic:return
	if playing:actor.phase=fposmod(actor.phase+minf(.1,dt)*speed/actor.meta.durations[actor.clip],1.0)
	if automatic:
		clock=fposmod(clock+minf(.1,dt)/6,2.0)
		actor.amount=.5-.5*cos(PI*clock)
	actor.sample_pose()
	panel.update_time()

func set_branch(k:int) -> void:
	actor.branch=k
	actor.sample_pose()
	panel.refresh()

func set_amount(a:float) -> void:
	automatic=false
	actor.amount=a
	actor.sample_pose()
	panel.refresh()

func toggle_auto() -> void:
	automatic=not automatic
	clock=acos(1-2*actor.amount)/PI
	panel.refresh()

func toggle_pause() -> void:
	playing=not playing
	panel.refresh()

func motion(k:int) -> void:
	actor.clip=k
	playing=k!=6
	actor.phase=0.
	actor.sample_pose()
	panel.refresh()

func seek(f:float) -> void:
	playing=false
	actor.phase=f
	actor.sample_pose()
	panel.refresh()

func outfit(bits:int) -> void:
	actor.wear(bits)
	actor.sample_pose()
	panel.refresh()

func toggle_slot(k:String) -> void:
	outfit(actor.outfit^int(actor.SLOTS[k]))

func switch_clay() -> void:
	actor.clay=not actor.clay
	actor.sample_pose()

func switch_speed() -> void:
	speed=.5 if speed==1 else 1.

func camera() -> void:
	stage.cam.h_offset=stage.zoom*170./820.
	stage.cam.v_offset=-stage.zoom*56./820.
	stage.refresh()

func view(k:String) -> void:
	if k in ["front","side","back"]:
		stage.yaw={"front":0.,"side":-PI*.5,"back":PI}[k]
		stage.lift=.02
	else:
		focus=k
		stage.center.y={"reset":.94,"face":1.42,"waist":.93}[k]
		stage.zoom=2.69 if k=="reset" else 1.36
		stage.yaw=-.48
		stage.lift=.095
	camera()

func _unhandled_input(event:InputEvent) -> void:
	if event is InputEventMouseButton:
		if event.button_index==MOUSE_BUTTON_LEFT:dragging=event.pressed
		if event.pressed and event.button_index in [MOUSE_BUTTON_WHEEL_UP,MOUSE_BUTTON_WHEEL_DOWN]:
			stage.zoom=clampf(stage.zoom*(.89 if event.button_index==MOUSE_BUTTON_WHEEL_UP else 1.12),.55,4.)
			camera()
	if event is InputEventMouseMotion and dragging:
		if (event.button_mask & MOUSE_BUTTON_MASK_LEFT)==0:
			dragging=false
			return
		stage.yaw-=event.relative.x*.008
		stage.lift=clampf(stage.lift+event.relative.y*.008,-1.7,1.7)
		camera()
