"""External canine pair in the shared face kit, matching liveTusks.ts in the constructor."""
import math
import bpy


# //#GPT: separate external teeth from the inner row so the skin fitting pass keeps them outside.
def make_tusks(upper, amount, missing, yellow, material):
    tag = "U" if upper else "L"
    if amount <= 0 or ("*", 3) in missing or (tag, 3) in missing:
        return None
    amount = min(1., amount)
    direction = -1 if upper else 1
    steps, rings = 14, 16
    show = min(1., amount*5)
    verts, faces = [], []

    def tri(a, b, c):
        faces.append((a, c, b) if upper else (a, b, c))

    for side in (-1, 1):
        first = len(verts)
        for j in range(rings+1):
            t = j/rings
            bend = 1-(1-t)**4
            x = (10 if upper else 18)+(-2 if upper else 6)*amount*(1.22*t-.22*t*t)
            y = direction*(-6+(9+(17 if upper else 20)*amount)*t)
            z = 3-(19 if upper else 16)*show*bend+amount*t**3*2.5
            rad = (4.6 if upper else 5.7)*(.62+.38*amount)*(1-t)**.46*(.83+.24*bend)*(.98-.12*t)
            for k in range(1 if j == rings else steps):
                a = k*2*math.pi/steps
                verts.append(((side*x+rad*math.cos(a))*.001, (z+rad*.94*math.sin(a))*.001, y*.001))
        for j in range(rings):
            for k in range(steps):
                a, b = first+j*steps+k, first+j*steps+(k+1)%steps
                c = first+rings*steps if j == rings-1 else a+steps
                tri(a, b, c)
                if j < rings-1:
                    tri(b, b+steps, c)
        for k in range(1, steps-1):
            tri(first, first+k+1, first+k)
    name = "Tusk_Upper" if upper else "Tusk_Lower"
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    for poly in mesh.polygons:
        poly.use_smooth = True
    tint = (0.9-.33*yellow, .86-.44*yellow, .74-.49*yellow)
    mesh.materials.append(material("tusk_ivory", color=tint, rough=.32))
    return obj
