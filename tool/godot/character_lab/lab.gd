extends Node3D
const Actor = preload("res://character.gd")
const Stage = preload("res://stage.gd")
const ACCENT := Color("fb923c")
const LIGHT := Color("edf3fb")
const DIM := Color("a1b4c8")
var stage := Stage.new()
var actor: Actor
var labels: Dictionary
var profiles: Dictionary = {}
var rows: Dictionary = {}
var controls := VBoxContainer.new()
var clips: Dictionary = {}
var status: Label
var pause: Button
var seek := HSlider.new()
var options := OptionButton.new()
var selected := ""
var take := ""
var paused := false
var stop_button: Button
var focus: Button
var wear: Dictionary = {}

func box(color: Color, radius:=6) -> StyleBoxFlat:
	var style := StyleBoxFlat.new()
	style.bg_color = color
	style.set_corner_radius_all(radius)
	style.set_content_margin_all(7)
	return style

func label(parent: Node, text: String, font:=15, color:=LIGHT) -> Label:
	var item := Label.new()
	item.text = text
	item.add_theme_font_size_override("font_size",font)
	item.add_theme_color_override("font_color",color)
	parent.add_child(item)
	return item

func button(parent: Node, text: String, action: Callable) -> Button:
	var item := Button.new()
	item.text = text
	item.add_theme_font_size_override("font_size",14)
	item.custom_minimum_size.y=34
	item.add_theme_stylebox_override("normal",box(Color("2a3545")))
	item.add_theme_stylebox_override("hover",box(Color("40516a")))
	item.add_theme_stylebox_override("pressed",box(Color("ab501a")))
	item.pressed.connect(action)
	parent.add_child(item)
	return item

func space(parent: Node) -> void:
	var pad := Control.new()
	pad.size_flags_horizontal=Control.SIZE_EXPAND_FILL
	parent.add_child(pad)

# //#GPT: discover only compatible model packages; a one-character export uses the same scene.
func _ready() -> void:
	var data: Dictionary=JSON.parse_string(FileAccess.get_file_as_string("res://lab.json"))
	labels=data.labels
	var layout := HBoxContainer.new()
	add_child(layout)
	layout.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	layout.add_theme_constant_override("separation",0)
	var left:=VBoxContainer.new()
	layout.add_child(left)
	left.size_flags_horizontal=Control.SIZE_EXPAND_FILL
	var top:=HBoxContainer.new()
	left.add_child(top)
	top.custom_minimum_size.y=52
	label(top,"   SF3D",19,ACCENT)
	label(top,"  /  "+labels.title,17)
	space(top)
	focus=button(top,labels.face,toggle_portrait)
	focus.toggle_mode=true
	button(top,labels.camera,reset_view)
	space_end(top)
	left.add_child(stage)
	stage.size_flags_vertical=Control.SIZE_EXPAND_FILL
	var motion:=HBoxContainer.new()
	left.add_child(motion)
	space(motion)
	var group:=ButtonGroup.new()
	for name_id in ["","Walk","Run","Punch","Squat"]:
		var item:=button(motion,labels.get(name_id,labels.rest),change_clip.bind(name_id))
		item.toggle_mode=true
		item.button_group=group
		clips[name_id]=item
	space(motion)
	var bar:=HBoxContainer.new()
	left.add_child(bar)
	space_end(bar)
	pause=button(bar,labels.pause,toggle_pause)
	seek.size_flags_horizontal=Control.SIZE_EXPAND_FILL
	seek.step=.001
	seek.max_value=1
	bar.add_child(seek)
	seek.value_changed.connect(scrub)
	space_end(bar)
	var hint:=label(left,labels.rotate,13,DIM)
	hint.horizontal_alignment=HORIZONTAL_ALIGNMENT_CENTER
	hint.custom_minimum_size.y=30
	var side:=PanelContainer.new()
	layout.add_child(side)
	side.custom_minimum_size.x=420
	var bg:=box(Color("141c28"),0)
	bg.set_content_margin_all(18)
	side.add_theme_stylebox_override("panel",bg)
	var panel:=VBoxContainer.new()
	side.add_child(panel)
	panel.add_theme_constant_override("separation",10)
	panel.add_child(options)
	options.custom_minimum_size.y=40
	for key in data.models:
		var caption: String = labels[key]
		if key in ["goblin","orc"] and FileAccess.file_exists("res://evolution.json"):
			caption += " → " + labels["orc" if key=="goblin" else "goblin"]
		options.add_item(caption)
		options.set_item_metadata(options.item_count-1,key)
	options.item_selected.connect(func(i:int): select(data.models[i]))
	var scroll:=ScrollContainer.new()
	scroll.size_flags_vertical=Control.SIZE_EXPAND_FILL
	scroll.horizontal_scroll_mode=ScrollContainer.SCROLL_MODE_DISABLED
	panel.add_child(scroll)
	controls.size_flags_horizontal=Control.SIZE_EXPAND_FILL
	controls.add_theme_constant_override("separation",5)
	scroll.add_child(controls)
	var reset:=HBoxContainer.new()
	panel.add_child(reset)
	button(reset,labels.start,initial).size_flags_horizontal=Control.SIZE_EXPAND_FILL
	button(reset,labels.reset,reset_all).size_flags_horizontal=Control.SIZE_EXPAND_FILL
	var files:=HBoxContainer.new()
	panel.add_child(files)
	button(files,labels.save,save_profile).size_flags_horizontal=Control.SIZE_EXPAND_FILL
	button(files,labels.load,load_profile).size_flags_horizontal=Control.SIZE_EXPAND_FILL
	button(files,labels.folder,open_folder)
	status=label(panel,labels.loading,13,DIM)
	await get_tree().process_frame
	select(data.models[0])

func toggle_portrait() -> void:
	stage.portrait=focus.button_pressed
	stage.zoom=1.0
	if actor and stage.portrait:
		stage.follow(actor)
	else:
		stage.frame()

func reset_view() -> void:
	stage.portrait=false
	focus.button_pressed=false
	stage.reset_camera()

func space_end(parent: Node) -> void:
	var pad:=Control.new()
	pad.custom_minimum_size.x=12
	parent.add_child(pad)

# //#GPT: the evolution panel owns the unsigned sliders.
func select(key:String) -> void:
	if actor:
		profiles[selected]=actor.settings()
		actor.free()
	for child in controls.get_children():
		child.free()
	rows.clear()
	wear.clear()
	selected=key
	for i in options.item_count:
		if options.get_item_metadata(i)==key:
			options.select(i)
	actor=Actor.new()
	stage.viewport.add_child(actor)
	if not actor.configure(key):
		status.text=labels.fail
		return
	if profiles.has(key):
		actor.restore(profiles[key])
	stop_button=null
	if actor.evolution:
		add_row("evolution",0,100)
		var bar:=HBoxContainer.new()
		controls.add_child(bar)
		button(bar,labels.to_goblin,actor.evolve_to.bind(0.0)).size_flags_horizontal=Control.SIZE_EXPAND_FILL
		stop_button=button(bar,labels.stop,actor.stop_evolution)
		button(bar,labels.to_orc,actor.evolve_to.bind(100.0)).size_flags_horizontal=Control.SIZE_EXPAND_FILL
	if not actor.equipment.is_empty():
		var bar:=GridContainer.new()
		bar.columns=2
		controls.add_child(bar)
		for gear_key in actor.equipment:
			var option:=CheckBox.new()
			option.text=actor.wardrobe[gear_key].get("label",labels.get(gear_key,gear_key))
			option.tooltip_text=option.text
			option.clip_text=true
			option.size_flags_horizontal=Control.SIZE_EXPAND_FILL
			option.add_theme_font_size_override("font_size",14)
			option.toggled.connect(func(on:bool):actor.equip(gear_key,on))
			bar.add_child(option)
			wear[gear_key]=option
	preload("res://long_arms.gd").controls(self)
	heading(labels.build)
	for k in Actor.BUILD:
		add_row(k,0,100)
	if actor.config.initial.has("reference"):
		add_row("reference",0,100)
	heading(labels.lab)
	for k in actor.config.fields:
		if k in ["longArms","giant","chitin"]:
			continue
		var limit: int=actor.config.limits[k]
		if k=="height":
			add_row(k,actor.config.min,actor.config.max)
		else:
			add_row(k,-limit,limit)
	refresh()
	change_clip(take)
	status.text=""

func heading(text:String) -> void:
	var title:=label(controls,text,17,ACCENT)
	title.custom_minimum_size.y=31
	title.vertical_alignment=VERTICAL_ALIGNMENT_CENTER

func add_row(k:String, low:int, high:int) -> void:
	var row:=HBoxContainer.new()
	row.custom_minimum_size.y=26 if actor.evolution else 32
	controls.add_child(row)
	label(row,labels[k],14).custom_minimum_size.x=138
	var slide:=HSlider.new()
	var fill := box(ACCENT,3)
	fill.set_content_margin_all(3)
	var rail := box(Color("3a495b"),3)
	rail.set_content_margin_all(3)
	slide.add_theme_stylebox_override("slider",rail)
	slide.add_theme_stylebox_override("grabber_area",fill)
	slide.add_theme_stylebox_override("grabber_area_highlight",fill)
	slide.size_flags_horizontal=Control.SIZE_EXPAND_FILL
	slide.size_flags_vertical=Control.SIZE_SHRINK_CENTER
	slide.min_value=low
	slide.max_value=high
	slide.step=1
	row.add_child(slide)
	var amount:=label(row,"",14)
	amount.horizontal_alignment=HORIZONTAL_ALIGNMENT_RIGHT
	amount.custom_minimum_size.x=60
	rows[k]=[slide,amount]
	slide.value_changed.connect(func(value:float):
		actor.stop_evolution()
		actor.apply({k:value})
		refresh()
		status.text=""
	)

func refresh() -> void:
	for key in wear:
		wear[key].set_pressed_no_signal(actor.equipment[key].visible)
	for k in rows:
		var value: float=actor.values[k]
		rows[k][0].set_value_no_signal(value)
		rows[k][1].text=str(roundi(value))+(" "+labels.cm if k=="height" else "%")
	stage.height=actor.values.height*.01
	var ratio: float = actor.values.get("evolution",100.0 if selected=="orc" else 0.0)
	stage.reach=maxf(1, (1.0 + .002*ratio) * (1.0 + .006*actor.values.arms
		+ .0035*actor.values.get("longArms",0) + .003*actor.values.shoulders + .002*actor.values.hands - .005*actor.values.legs))
	stage.frame()

func initial() -> void:
	actor.stop_evolution()
	actor.apply(actor.config.initial)
	for key in wear:
		actor.equip(key,true)
	refresh()

func reset_all() -> void:
	actor.stop_evolution()
	var params: Dictionary=actor.config.base.duplicate()
	if actor.evolution:
		params.evolution=actor.config.initial.evolution
	params.merge({"lean":0,"muscle":0,"full":0,"reference":0})
	actor.apply(params)
	refresh()

func change_clip(id:String) -> void:
	take=id
	paused=false
	actor.player.speed_scale=1
	actor.play(take)
	clips[id].button_pressed=true
	pause.text=labels.pause
	pause.disabled=id.is_empty()
	seek.editable=not id.is_empty()
	seek.set_value_no_signal(0)

func toggle_pause() -> void:
	paused=not paused
	actor.player.speed_scale=0 if paused else 1
	pause.text=labels.resume if paused else labels.pause

func scrub(t:float) -> void:
	if take.is_empty():
		return
	if not paused:
		toggle_pause()
	seek.set_value_no_signal(t)
	actor.player.seek(t*actor.player.current_animation_length,true)

# //#GPT: refresh after direct growth changes as well as tweened transitions.
func _process(_delta:float) -> void:
	if actor and stage.portrait:
		stage.follow(actor)
	if actor and stop_button:
		stop_button.disabled=not actor.evolving()
	if actor and (actor.evolving() or (stop_button and absf(rows.evolution[0].value-actor.values.evolution)>=.5)
			or (rows.has("chitin") and rows.chitin[0].value!=actor.values.chitin)
			or (rows.has("giant") and rows.giant[0].value!=actor.values.giant)
			or (rows.has("longArms") and rows.longArms[0].value!=actor.values.longArms)):
		refresh()
	if actor and not take.is_empty() and not paused and actor.player.current_animation_length>0:
		seek.set_value_no_signal(actor.player.current_animation_position/actor.player.current_animation_length)

func file_path() -> String:
	return "user://"+selected+".json"

func save_profile() -> void:
	var file:=FileAccess.open(file_path(),FileAccess.WRITE)
	if not file:
		status.text=labels.fail
		return
	file.store_string(JSON.stringify(actor.settings(),"  "))
	file.flush()
	status.text=(labels.saved if file.get_error()==OK else labels.fail)+"  ·  "+selected+".json"

func load_profile() -> void:
	if not FileAccess.file_exists(file_path()):
		status.text=labels.empty
		return
	var parser:=JSON.new()
	if parser.parse(FileAccess.get_file_as_string(file_path()))==OK and actor.restore(parser.data):
		refresh()
		status.text=labels.loaded+"  ·  "+selected+".json"
	else:
		status.text=labels.fail

func open_folder() -> void:
	OS.shell_open(OS.get_user_data_dir())
