extends "res://matrix.gd"
# Copy render_morph_matrix.gd as matrix.gd into the output project.
# Pass the prior matrix directory after --. Resolution 1800x1040.
const PAIRS := ["1_0","2_1","3_2","0_3"]
const ORDER := ["Run","Run","Walk","Squat"]
const WIDTH := 590
const HEIGHT := 444
const COUNT := 72
var views: Array[Dictionary]=[]
var before: String
var toes:=false

# //#GPT: identical cameras, scale and floor for each pair, with no vertical tracking on feet.
func pane(c:Dictionary,col:int,row:int) -> void:
    var vp:=SubViewport.new()
    vp.size=Vector2i(WIDTH,HEIGHT)
    vp.render_target_update_mode=SubViewport.UPDATE_ALWAYS
    vp.msaa_3d=Viewport.MSAA_2X
    var a: Node3D=c.obj
    vp.world_3d=World3D.new() if col==0 else a.get_world_3d()
    root.add_child(vp)
    if col==0:
        a.reparent(vp)
        for light in root.get_children():
            if light is DirectionalLight3D:vp.add_child(light.duplicate())
    var cam:=Camera3D.new()
    vp.add_child(cam)
    cam.projection=Camera3D.PROJECTION_ORTHOGONAL
    cam.size=[1.23,.69,.214 if toes else .36][col]
    cam.environment=camera.environment
    cam.make_current()
    var tile:=TextureRect.new()
    tile.texture=vp.get_texture()
    tile.position=Vector2(5+600*col,123+455*row)
    root.add_child(tile)
    views.append({"vp":vp,"cam":cam,"tile":tile,"c":c,"col":col})
    if col<2 or toes:
        var line:=ColorRect.new()
        line.color=Color("f7ad5e")
        line.size=Vector2(WIDTH,2)
        line.position=tile.position+Vector2(0,HEIGHT-66)
        root.add_child(line)
        views.back().line=line
    if col==0:
        var tag:=text_at("До" if row==0 else "После",int(tile.position.x+14),int(tile.position.y+9),"b4c6d9" if row==0 else "ffb65d",24)
        views.back().tag=tag

# //#GPT: optionally isolate the toe change against the grounded version.
func setup(n:int) -> void:
    for v in views:
        for field in ["tile","line","vp","tag"]:
            if v.has(field):v[field].queue_free()
    views.clear()
    cells.clear()
    await process_frame
    var pair:String=PAIRS[n]
    var key:String=ORDER[n] if not toes else ("Run" if n%2==0 else "Walk")
    title.text=NAMES[int(pair[0])]+" → "+NAMES[int(pair[2])]+"   /   100%"
    label.text=LABELS[CLIPS.find(key)]
    var current:=ProjectSettings.globalize_path("res://")
    for row in 2:
        folder=before if row==0 else current
        cell(pair+"_100",row,0 if row==0 else 4,summary.pairs[pair].a[0])
        var c:Dictionary=cells.back()
        c.p.play(key)
        for col in 3:pane(c,col,row)
    folder=current
    await process_frame

# //#GPT: the camera follows the horizontal root displacement only.
func capture(u:float,file:String) -> void:
    for c in cells:
        var p:AnimationPlayer=c.p
        p.seek(p.current_animation_length*u,true)
        c.sk.force_update_all_bone_transforms()
    for v in views:
        var c:Dictionary=v.c
        var hip:Vector3=c.sk.to_global(c.sk.get_bone_global_pose(c.hips).origin)
        var cam:Camera3D=v.cam
        var point:=hip
        var dir:=Vector3(-1,0,0)
        if v.col==2 and toes:
            var toe:int=c.sk.find_bone("mixamorigLeftToeBase")
            point=c.sk.to_global(c.sk.get_bone_global_pose(toe).origin)
            point.y=cam.size*(.5-66./HEIGHT)
            dir=Vector3(-1,0,.24)
        elif v.col==2:
            point.y-=.046
            dir=Vector3(-.44,-.06,1)
        else:
            point.y=cam.size*(.5-66./HEIGHT)
        cam.position=point+dir*2.
        cam.look_at(point)
    await process_frame
    await RenderingServer.frame_post_draw
    if root.get_texture().get_image().save_jpg(folder+file+".jpg",.95)!=OK:
        quit(1)

# //#GPT: capture the support interval in slow motion or the whole cycle.
func _run() -> void:
    var args:=OS.get_cmdline_user_args()
    toes=args.has("toes")
    before=args[0].trim_suffix("/")+"/"
    folder=ProjectSettings.globalize_path("res://")
    summary=JSON.parse_string(FileAccess.get_file_as_string(before+"matrix.json"))
    stage()
    for child in root.get_children():
        if child is Control and child.position.y>=65:child.hide()
    for col in 3:
        var h:=text_at(["Профиль","Стопы  /  линия пола","Перекат стопы" if toes else "Таз и бёдра"][col],600*col,75,"b8d3ec",23)
        h.size=Vector2(600,36)
        h.horizontal_alignment=HORIZONTAL_ALIGNMENT_CENTER
    var sub:="toes" if toes else "frames"
    DirAccess.make_dir_recursive_absolute(folder+sub)
    for n in 4:
        await setup(n)
        var phase:float=[2./3.,.84,2./3.,.84][n] if toes else [2./3.,1./6.,.32,.5][n]
        await capture(phase,("toe" if toes else "compare")+str(n))
        if not args.has("quick"):
            for k in COUNT:
                var u:=float(k)/COUNT
                if toes:u=(.46 if n%2==0 else .60)+u*.36
                await capture(u,sub+"/%04d"%(n*COUNT+k))
        print("OK ",PAIRS[n]," ",label.text)
    quit()
