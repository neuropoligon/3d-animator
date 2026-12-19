extends RefCounted

# //#GPT: offer chitin on rigs carrying the goblin surface. Sliders stay
# independent of ordinary arm length, hand size and the active body build.
static func controls(lab) -> void:
	var actor=lab.actor
	if not actor.config.fields.has("longArms"):
		return
	lab.add_row("longArms",0,100)
	if actor.config.fields.has("giant"):
		lab.add_row("giant",0,100)
	if actor.config.has("reach"):
		if actor.config.fields.has("chitin"):
			lab.add_row("chitin",0,100)
		var bar:=GridContainer.new()
		bar.columns=2
		lab.controls.add_child(bar)
		for key in actor.config.reach:
			var btn=lab.button(bar,lab.labels[key],actor.grow_to.bind(key))
			btn.size_flags_horizontal=Control.SIZE_EXPAND_FILL

# //#GPT: preserve the live face, equipment and gait phase. Use a signed
# build value so changing from a heavy body to a lean one passes through zero.
static func transition(actor,key:String,seconds:float) -> Tween:
	var target:Dictionary=actor.config.reach[key]
	var start:Dictionary=actor.values.duplicate()
	var step:=func(t:float):
		var next:Dictionary={}
		for field in actor.config.fields:
			next[field]=lerpf(start[field],target[field],t)
		var build:=lerpf(start.full-start.lean,target.full-target.lean,t)
		next.full=maxf(0,build)
		next.lean=maxf(0,-build)
		next.muscle=lerpf(start.muscle,target.muscle,t)
		for field in ["reference","evolution"]:
			if start.has(field):
				next[field]=lerpf(start[field],0,t)
		actor.apply(next)
	if seconds<=0:
		step.call(1.0)
		return null
	var tween:Tween=actor.create_tween().set_trans(Tween.TRANS_SINE).set_ease(Tween.EASE_IN_OUT)
	tween.tween_method(step,0.0,1.0,seconds)
	return tween
