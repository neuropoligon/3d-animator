extends Node

const Stage = preload("res://stage.gd")
var words: Dictionary=JSON.parse_string(FileAccess.get_file_as_string("res://ui.json"))
var stage: Stage
var model_index:=0
var action:=0
var seconds:=0.0
var manual:=Vector2(0,.5)
var auto_move:=true
var paused:=false
var active_ik:=true
var heading: Label
var status: Label

func _caption(at: Vector2, size: int, color: String) -> Label:
    var label:=Label.new()
    var font:=SystemFont.new()
    font.font_names=PackedStringArray(["Segoe UI","Arial"])
    font.font_weight=600
    label.add_theme_font_override("font",font)
    label.add_theme_font_size_override("font_size",size)
    label.add_theme_color_override("font_color",Color(color))
    label.position=at
    add_child(label)
    return label

func _ready() -> void:
    var bg:=ColorRect.new()
    bg.color=Color("101825")
    bg.size=Vector2(1800,1000)
    add_child(bg)
    _caption(Vector2(32,18),30,"ffae54").text=words.title
    heading=_caption(Vector2(695,18),30,"e1edff")
    status=_caption(Vector2(34,847),24,"a9c7e7")
    _caption(Vector2(34,931),21,"d0def1").text=words.help
    _load_pair()
    RenderingServer.frame_pre_draw.connect(_sync)

func _sync() -> void:
    if is_instance_valid(stage): stage.sync()

func _load_pair() -> void:
    if stage: stage.free()
    seconds=0
    stage=Stage.new()
    add_child(stage)
    stage.build(model_index,action,Vector2(22,95),Vector2i(1050,718),Vector2(1086,95),Vector2i(692,718))
    stage.camera.size=3.08
    stage.detail.size=1.98
    stage.pair.aim.active=active_ik
    heading.text=words.models[model_index]+"    /    "+words.modes[action]
    stage.pair.sample(seconds,manual,auto_move)
    _status()

func _status() -> void:
    status.text=words.ik+"    "+("IK" if active_ik else words.off)+"       /       "+words.aim+"    "+(words.auto if auto_move else words.manual)
    if paused: status.text+="       /       "+words.paused

func _process(delta: float) -> void:
    if not paused: seconds+=minf(delta,.05)
    stage.pair.sample(seconds,manual,auto_move)

# //#GPT: dragging steers the opponent and target height independently
# of the clip. Pause lets the player test pure runtime aiming.
func _input(event: InputEvent) -> void:
    if event is InputEventMouseMotion or event is InputEventMouseButton:
        if (event.button_mask & MOUSE_BUTTON_MASK_LEFT)!=0:
            manual.x=clampf(1.7-event.position.x/1800.*3.4,-1.7,1.7)
            manual.y=clampf(1.-(event.position.y-95.)/718.,0.,1.)
            auto_move=false
            _status()
    if event is InputEventKey and event.pressed and not event.echo:
        var key: Key=event.physical_keycode
        if key==0: key=event.keycode
        match key:
            KEY_1,KEY_2,KEY_3:
                model_index=key-KEY_1
                _load_pair()
            KEY_Q,KEY_W,KEY_E:
                action=[KEY_Q,KEY_W,KEY_E].find(key)
                _load_pair()
            KEY_SPACE: paused=not paused
            KEY_A: auto_move=true
            KEY_I:
                active_ik=not active_ik
                stage.pair.aim.active=active_ik
        _status()
