extends SceneTree
const Driver = preload("res://sf3d_joints.gd")

# //#GPT: Drive the same leg arc at different sample rates, including a pause and a seek.
func sample(rate: int) -> float:
	var driver := Driver.new()
	var dt := 1.0/rate
	driver.settle(Vector2.ZERO,"walk",0)
	var up := Vector2(1.0,0.0)
	var lift := driver.settle(up,"walk",dt)
	var lag := Vector2.ZERO
	for i in range(1,rate/5+1):
		lag = driver.settle(up*(1.0-i*dt*3.0),"walk",(i+1)*dt)
	var paused := driver.settle(driver.previous,"walk",driver.hem_time)
	var back := driver.settle(Vector2.ZERO,"walk",0.0)
	driver.settle(up,"walk",dt)
	var switch := driver.settle(Vector2.ZERO,"idle",2*dt)
	driver.settle(up,"idle",3*dt)
	var seek := driver.settle(Vector2.ZERO,"idle",1.0)
	driver.settle(up,"idle",1.0+dt)
	for i in range(1,rate+1):
		driver.settle(Vector2.ZERO,"idle",1.0+(i+1)*dt)
	var rest := driver.hanging.length()
	driver.free()
	if lift != Vector2.ZERO or lag.y != 0.0 or lag != paused or rest > 0.001: return -1
	if back != Vector2.ZERO or switch != Vector2.ZERO or seek != Vector2.ZERO: return -1
	return lag.x

# //#GPT: The free skirt follows gravity at the same speed regardless of sample rate.
func fall(rate: int) -> float:
	var fabric := Driver.Support.new()
	fabric.follow(0.0,"walk",0)
	for i in range(1,rate/5+1):
		fabric.follow(-.4*i*5.0/rate,"walk",float(i)/rate)
	var value := fabric.swing
	assert(fabric.follow(-.4,"walk",.2)==value)
	assert(fabric.follow(.3,"walk",.2)==.3)
	assert(fabric.follow(.1,"walk",0)==.1)
	assert(fabric.follow(-.15,"other",.01)==-.15)
	assert(fabric.follow(.2,"other",1.0)==.2)
	return value

func _initialize():
	var a := fall(30)
	var b := fall(120)
	print("HEM_SWING ",a," ",b)
	assert(a>-.4 and a<-.15 and absf(a-b)<.01)
	var low := sample(30)
	var high := sample(120)
	print("HEM_LAG ",low," ",high)
	quit(0 if low > 0.05 and low <= 0.24 and absf(low-high)<0.015 else 1)
