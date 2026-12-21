extends SceneTree
# Run with --path <matrix folder> --resolution 1800x1040 --fixed-fps 30 --script <this file>.
const NAMES := ["Герой", "Сильный", "Гигант", "Худой"]
const CLIPS := ["Walk","Run","Punch","Squat"]
const LABELS := ["Ходьба","Бег","Удар","Приседание"]
const VIEWS := ["Спереди","Сбоку","Сзади"]
const W := 1800
const H := 1040
var folder: String
var camera: Camera3D
var label: Label
var title: Label
var captions: Array[Label]=[]
var cells: Array[Dictionary]=[]
var summary: Dictionary

func _initialize() -> void:
    _run.call_deferred()

func text_at(s: String, x: int, y: int, color: String, size: int) -> Label:
    var l:=Label.new()
    var f:=SystemFont.new()
    f.font_names=PackedStringArray(["Segoe UI","Arial"])
    f.font_weight=640
    l.add_theme_font_override("font",f)
    l.add_theme_font_size_override("font_size",size)
    l.add_theme_color_override("font_color",Color(color))
    l.text=s
    l.position=Vector2(x,y)
    root.add_child(l)
    return l

func stage() -> void:
    root.content_scale_size=Vector2i(W,H)
    root.content_scale_mode=Window.CONTENT_SCALE_MODE_CANVAS_ITEMS
    camera=Camera3D.new()
    root.add_child(camera)
    camera.position=Vector3(0,0,9)
    camera.projection=Camera3D.PROJECTION_ORTHOGONAL
    var env:=Environment.new()
    env.background_mode=Environment.BG_COLOR
    env.background_color=Color("162333")
    env.ambient_light_source=Environment.AMBIENT_SOURCE_COLOR
    env.ambient_light_color=Color("e0edff")
    env.ambient_light_energy=.42
    camera.environment=env
    for desc in [[Vector3(-36,-36,0),Color("fff0d6"),1.15],[Vector3(-20,135,0),Color("b8daff"),1.3],[Vector3(-10,48,0),Color("fffafa"),.35]]:
        var light:=DirectionalLight3D.new()
        light.rotation_degrees=desc[0]
        light.light_color=desc[1]
        light.light_energy=desc[2]
        root.add_child(light)
    var bar:=ColorRect.new()
    bar.color=Color("0d1724")
    bar.size=Vector2(W,65)
    root.add_child(bar)
    text_at("SF3D    /    Mixamo",25,12,"ffb65d",26)
    title=text_at("",485,12,"dbe9f7",26)
    label=text_at("",1370,14,"b6d2e6",24)
    for col in 6:
        var l:=text_at(["Основа","25%","50%","75%","100%","Образец"][col],300*col,74,"8ccdf2" if col==5 else ("ffb65d" if col==4 else "adbed1"),21)
        l.size=Vector2(300,35)
        l.horizontal_alignment=HORIZONTAL_ALIGNMENT_CENTER
    for row in 3:
        var y:=114+row*306
        var line:=ColorRect.new()
        line.color=Color("364559")
        line.position=Vector2(0,y)
        line.size=Vector2(W,2)
        root.add_child(line)
        captions.append(text_at("",18,y+6,"dbe9f7",19))

# //#GPT: preserve the GLB skeleton and materials layout, substituting only a
# common studio material. Normalise display height, not bone or asset scale.
func cell(name: String,row: int,col: int,h: float) -> void:
    var doc:=GLTFDocument.new()
    var state:=GLTFState.new()
    state.handle_binary_image=0
    var e:=doc.append_from_file(folder+name+".glb",state)
    if e!=OK:
        print("FAILED ",name," ",e)
        quit(1)
        return
    var actor:=doc.generate_scene(state,60.) as Node3D
    root.add_child(actor)
    actor.scale=Vector3.ONE/h
    var mat:=StandardMaterial3D.new()
    mat.albedo_color=Color("7cabc9" if col==5 else ("8e9ca9" if col==0 else ("d6a168" if col==4 else "bea386")))
    mat.roughness=.76
    for m in actor.find_children("*","MeshInstance3D",true,false):
        m.material_override=mat
        m.extra_cull_margin=6.
    var p:=actor.find_children("*","AnimationPlayer",true,false)[0] as AnimationPlayer
    var s:=actor.find_children("*","Skeleton3D",true,false)[0] as Skeleton3D
    p.speed_scale=0
    cells.append({"obj":actor,"p":p,"sk":s,"col":col,"row":row,"name":name,"hips":s.find_bone("mixamorigHips")})

func snap(angle:int,key:String,phase:float,out:String) -> void:
    var scale:=194. if key=="" else (203. if key=="Punch" else 231.)
    camera.size=H/scale
    label.text=VIEWS[angle]+"    /    "+("Т-поза" if key=="" else LABELS[CLIPS.find(key)])
    for c in cells:
        var p:AnimationPlayer=c.p
        var sk:Skeleton3D=c.sk
        var obj:Node3D=c.obj
        if key!="":
            if p.current_animation!=key:p.play(key)
            p.seek(phase*p.current_animation_length,true)
            sk.force_update_all_bone_transforms()
        obj.position=Vector3.ZERO
        obj.rotation.y=[0.,-PI/2.,PI][angle]
        var offset:=0.
        if key!="" and c.hips>=0:
            var delta:=sk.get_bone_global_pose(c.hips).origin-sk.get_bone_global_rest(c.hips).origin
            offset=(sk.global_basis*delta).x
        obj.position=Vector3((150+c.col*300-W*.5)/scale-offset,(H*.5-(377+c.row*306))/scale,0)
    await process_frame
    await RenderingServer.frame_post_draw
    if root.get_texture().get_image().save_jpg(out,.94)!=OK:
        push_error("Could not save frame "+out)
        quit(1)

func _run() -> void:
    folder=ProjectSettings.globalize_path("res://")
    summary=JSON.parse_string(FileAccess.get_file_as_string(folder+"matrix.json"))
    var args:=OS.get_cmdline_user_args()
    var quick:="quick" in args
    var dest:=folder+("proof/" if quick else "frames/")
    DirAccess.make_dir_recursive_absolute(dest)
    stage()
    for i in [0,1,2,3]:
        if not (str(i) in args or "all" in args): continue
        title.text="Основа   /   "+NAMES[i]+"     ·     "+str(roundi(100.*summary.pairs[str(i)+"_"+str((i+1)%4)].a[0]))+" см"
        var row:=0
        for j in 4:
            if i==j:continue
            captions[row].text="→  "+NAMES[j]
            var name:=str(i)+"_"+str(j)
            var spec:Dictionary=summary.pairs[name]
            cell("base"+str(i),row,0,spec.a[0])
            for k in 4:cell(name+"_"+str((k+1)*25),row,k+1,spec.a[0])
            cell("base"+str(j),row,5,spec.b[0])
            row+=1
        await process_frame
        await RenderingServer.frame_post_draw
        for angle in 3:
            await snap(angle,"",0.,dest+str(i)+"_rest_"+str(angle)+".jpg")
        var count:=0
        for angle in 3:
            for clip in CLIPS:
                var frames:=1 if quick else 24
                for j in frames:
                    var phase:=(.36 if clip!="Squat" else .50) if quick else float(j)/frames
                    await snap(angle,clip,phase,dest+str(i)+"_%04d.jpg"%count)
                    count+=1
            print("RENDER ",i," ",angle," ",count)
        for c in cells:c.obj.free()
        cells.clear()
    quit()
