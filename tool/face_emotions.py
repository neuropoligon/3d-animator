"""Explicit acting tags over the existing phonemes. Neutral and untagged clips pass through."""
import re

POSES = {
    "anger": {"browDown":1,"eyeWide":0.31,"noseSneer":0.8,"mouthUpperUp":0.9,"mouthLowerDown":0.85,"mouthStretch":0.11,"jawOpen":1,"browOuterUp":0.18,"mouthFrown":0.29},
    "frown": {"browDown":1,"eyeSquint":0.8,"mouthFrown":0.86,"mouthPress":0.4},
    "fear": {"browInnerUp":1,"browOuterUp":0.04,"eyeWide":1,"mouthFrown":0.4,"mouthStretch":0.5,"mouthLowerDown":0.6,"jawOpen":0.8},
    "surprise": {"browInnerUp":0.68,"browOuterUp":1,"eyeWide":1,"mouthFunnel":0.95,"jawOpen":0.77,"mouthPucker":0.33},
    "smile": {"browInnerUp":0.86,"browOuterUp":0.28,"eyeSquint":0.52,"cheekSquint":0.67,"mouthSmile":1,"eyeWide":0.4},
}
TAGS = {
    "anger": ("злоба", "злость", "злобно", "ярость", "в ярости", "anger", "angry", "rage"),
    "frown": ("хмурится", "хмуро", "нахмурился", "frown", "frowning"),
    "fear": ("ужас", "в ужасе", "испуг", "terror", "terrified"),
    "surprise": ("удивление", "удивленно", "surprise", "surprised"),
    "smile": ("улыбка", "улыбается", "с улыбкой", "smile", "smiling"),
}


# //#GPT: match whole tag chunks, leaving compound acting directions to the original analyser.
def tagged(text):
    chunks = {x.strip() for x in re.split("[,;]", (text or "").lower().replace("ё","е"))}
    return next((name for name, words in TAGS.items() if chunks.intersection(words)), None)


# //#GPT: keep the original phoneme timing, move to the wide pose only on stressed openings.
def mix(clip, keys):
    src = clip["curves"]
    n, fps = clip["frames"], clip["fps"]
    output = None
    for seg in clip.get("emotion", {}).get("segments", []):
        name = tagged(seg.get("tag"))
        if not name:
            continue
        if output is None:
            output = {k:list(v) for k,v in src.items()}
        pose = POSES[name]
        for i in range(n):
            t = i/fps - clip["lead_in"]
            ramp = min(t-seg["t0"], seg["t1"]-t) / .16
            if ramp <= 0:
                continue
            fade = min(1., ramp)
            fade *= fade*(3-2*fade)
            def value(k):
                return src[k][i] if k in src else 0.
            jaw = value("jawOpen")
            rounding = max(value("mouthPucker"), value("mouthFunnel"))
            for k in keys:
                base = k.removesuffix("Left").removesuffix("Right")
                if base == "jawOpen" or base not in pose:
                    continue
                target = pose[base]
                if base.startswith("eye"):
                    target *= 1-value("eyeBlink"+k[len(base):])
                elif base.startswith("mouth"):
                    target *= (1-.85*rounding) if base not in ("mouthPucker","mouthFunnel") else (.3+.7*jaw)
                    target *= .65+.35*min(1., jaw/.65) if base in ("mouthUpperUp","mouthLowerDown") else 1.
                if k not in output:
                    output[k] = [0.]*n
                output[k][i] = max(value(k), target*fade)
            if "jawExpress" in keys and "jawOpen" in src and "jawOpen" in pose:
                amount = fade * pose["jawOpen"] * min(1., max(0., (jaw-.18)/.5))
                if "jawExpress" not in output:
                    output["jawExpress"] = [0.]*n
                output["jawExpress"][i] = amount * min(1.,jaw*1.48)
                output["jawOpen"][i] = (1-amount)*jaw
    return src if output is None else output
