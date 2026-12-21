extends CanvasLayer
var text:Dictionary
var root
var col:VBoxContainer
var timeline:HSlider
var morph:HSlider
var run:Button
var morph_run:Button
var controls:Dictionary={}
var slots:Dictionary={}
var percent:Label
var status:Label
var seek:Label
var verbs:Array[Button]=[]

func box(parent:Control) -> HBoxContainer:
	var h:=HBoxContainer.new()
	h.add_theme_constant_override("separation",7)
	parent.add_child(h)
	return h

func block(parent:Control,bounds:Rect2,bg:Color) -> PanelContainer:
	var node:=PanelContainer.new()
	node.position=bounds.position
	node.size=bounds.size
	var s:=StyleBoxFlat.new()
	s.bg_color=bg
	s.content_margin_left=16
	s.content_margin_right=16
	s.content_margin_top=12
	s.content_margin_bottom=10
	node.add_theme_stylebox_override("panel",s)
	parent.add_child(node)
	return node

func label(parent:Control,word:String,title:=false) -> Label:
	var node:=Label.new()
	node.text=word
	node.add_theme_font_size_override("font_size",18 if title else 15)
	node.add_theme_color_override("font_color",Color("#ffb166" if title else "#d7e4f2"))
	node.size_flags_horizontal=Control.SIZE_EXPAND_FILL
	parent.add_child(node)
	return node

func button(row:Control,key:String,action:Callable,toggle:=false) -> Button:
	var btn:=Button.new()
	btn.text=text[key]
	btn.toggle_mode=toggle
	btn.size_flags_horizontal=Control.SIZE_EXPAND_FILL
	btn.custom_minimum_size.y=34
	btn.add_theme_font_size_override("font_size",15)
	for state in ["normal","pressed","hover","hover_pressed","disabled"]:
		var bg:=StyleBoxFlat.new()
		bg.bg_color=Color("#b25419" if state.contains("pressed") else ("#394e64" if state=="hover" else "#27374a"))
		bg.set_corner_radius_all(5)
		btn.add_theme_stylebox_override(state,bg)
	btn.pressed.connect(action)
	row.add_child(btn)
	return btn

func slider(row:Control,action:Callable) -> HSlider:
	var s:=HSlider.new()
	s.max_value=1
	s.step=.001
	s.size_flags_horizontal=Control.SIZE_EXPAND_FILL
	s.custom_minimum_size.y=26
	s.value_changed.connect(action)
	row.add_child(s)
	return s

func space() -> void:
	var c:=Control.new()
	c.custom_minimum_size.y=9
	col.add_child(c)

# //#GPT: body phase and evolution have separate clocks. Wardrobe changes never reset either.
func setup(lab:Node) -> void:
	root=lab
	text=JSON.parse_string(FileAccess.get_file_as_string("res://ui.json"))
	var canvas:=Control.new()
	canvas.mouse_filter=Control.MOUSE_FILTER_IGNORE
	add_child(canvas)
	col=VBoxContainer.new()
	col.add_theme_constant_override("separation",7)
	block(canvas,Rect2(980,0,340,820),Color("#101b29")).add_child(col)
	label(col,text.brand+"   /   "+text.title,true)
	space()
	var h:=box(col)
	for k in ["giant","long"]:
		controls[k]=button(h,k,root.set_branch.bind(int(k=="long")),true)
	h=box(col)
	label(h,text.evolution)
	percent=label(h,"",true)
	percent.horizontal_alignment=HORIZONTAL_ALIGNMENT_RIGHT
	morph=slider(col,root.set_amount)
	h=box(col)
	for k in ["hero","mid","reset"]:
		var a:=float(h.get_child_count())*.5
		button(h,k,root.set_amount.bind(a)).text=str(int(a*100))+"%"
	morph_run=button(col,"auto",root.toggle_auto,true)
	space()
	label(col,text.equip,true)
	h=box(col)
	for k in ["shirt","pants","plate","cuff","shoe"]:
		if h.get_child_count()==2:h=box(col)
		slots[k]=button(h,k,root.toggle_slot.bind(k),true)
	h=box(col)
	button(h,"all",root.outfit.bind(31))
	button(h,"none",root.outfit.bind(0))
	space()
	label(col,text.view,true)
	h=box(col)
	for k in ["front","side","back","reset","face","waist"]:
		if h.get_child_count()==3:h=box(col)
		button(h,k,root.view.bind(k))
	button(col,"clay",root.switch_clay,true)
	button(col,"slow",root.switch_speed,true)
	space()
	label(col,text.viewHint)
	var foot:=VBoxContainer.new()
	block(canvas,Rect2(0,707,980,113),Color("#0c1521")).add_child(foot)
	h=box(foot)
	for id in root.actor.meta.clips.size():
		verbs.append(button(h,root.actor.meta.clips[id],root.motion.bind(id),true))
	h=box(foot)
	run=button(h,"pause",root.toggle_pause)
	run.size_flags_horizontal=Control.SIZE_SHRINK_BEGIN
	run.custom_minimum_size.x=125
	timeline=slider(h,root.seek)
	timeline.size_flags_vertical=Control.SIZE_SHRINK_CENTER
	seek=label(h,"")
	seek.size_flags_horizontal=Control.SIZE_SHRINK_END
	seek.custom_minimum_size.x=60
	status=label(block(canvas,Rect2(12,10,295,44),Color("#101b29dc")),"")
	refresh()

func refresh() -> void:
	var a=root.actor
	controls.giant.button_pressed=a.branch==0
	controls.long.button_pressed=a.branch==1
	morph_run.button_pressed=root.automatic
	morph_run.text=text.stop if root.automatic else text.auto
	run.text=text.pause if root.playing else text.play
	run.disabled=a.clip==6
	timeline.editable=a.clip!=6
	for k in slots:slots[k].button_pressed=(a.outfit&int(a.SLOTS[k]))!=0
	for i in verbs.size():verbs[i].button_pressed=i==a.clip
	update_time()

func update_time() -> void:
	var a=root.actor
	morph.set_value_no_signal(a.amount)
	timeline.set_value_no_signal(a.phase)
	percent.text=str(roundi(100*a.amount))+"%"
	seek.text=str(roundi(100*a.phase))+"%"
	status.text=text.hero+"  →  "+(text.giant if a.branch==0 else text.long)+"    /    "+percent.text
