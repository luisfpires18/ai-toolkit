"""Example armatures that pass the rig contracts in asset/contracts/rigs/: a humanoid and a quadruped.

Bones only, no mesh: each builder states the contract's skeleton as rig.bone()/rig.chain() data, every rest roll 0,
facing -Y with +Z up and the character's left on +X. A build script copies the bone list it needs and moves the
joints onto its own mesh; retargeting (AIT-006) maps clips between these names.

  bash scripts/blender.sh asset/examples/rigs.py

Builds both, prints each check and exits 1 when one fails. Also writes asset/examples/out/humanoid.glb: the humanoid
with one clip, walk (in place, looping, frames 1..25, 24 fps), for the animation checks and the engine playback check:

  bash scripts/blender.sh asset/cli.py animation-check asset/examples/out/humanoid.glb --type humanoid
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from asset import anim, export, reset_scene, rig, validate  # noqa: E402


def humanoid_bones():
    """The woo-rts 24-bone standard on a 1.8 m figure."""
    bones = rig.chain(["Hips", "Spine02", "Spine01", "Spine", "neck", "Head"],
                      [(0, 0, 0.95), (0, 0, 1.05), (0, 0, 1.18), (0, 0, 1.30), (0, 0, 1.45), (0, 0, 1.55), (0, 0, 1.75)])
    bones += [rig.bone("head_end", (0, 0, 1.75), (0, 0, 1.81), parent="Head", connect=True, deform=False),
              rig.bone("headfront", (0, -0.10, 1.65), (0, -0.16, 1.64), parent="Head", deform=False)]
    for side, x in (("Left", 1), ("Right", -1)):
        bones += rig.chain([f"{side}Shoulder", f"{side}Arm", f"{side}ForeArm", f"{side}Hand"],
                           [(0.03 * x, 0, 1.42), (0.16 * x, 0, 1.42), (0.42 * x, 0, 1.42), (0.66 * x, 0, 1.42),
                            (0.76 * x, 0, 1.42)], parent="Spine")
        bones += rig.chain([f"{side}UpLeg", f"{side}Leg", f"{side}Foot", f"{side}ToeBase"],
                           [(0.10 * x, 0, 0.95), (0.10 * x, 0, 0.50), (0.10 * x, 0, 0.08), (0.10 * x, -0.12, 0.03),
                            (0.10 * x, -0.20, 0.02)], parent="Hips")
    return bones


def quadruped_bones():
    """The woo-rts mount base on a 0.9 m-high body 1.2 m long: Body runs from the croup forward to Chest."""
    bones = rig.chain(["Body", "Chest"], [(0, 0.6, 0.9), (0, 0, 0.9), (0, -0.6, 0.92)])
    bones += rig.chain(["Neck", "Head"], [(0, -0.6, 1.0), (0, -0.85, 1.4), (0, -1.25, 1.25)], parent="Chest")
    bones.append(rig.bone("Tail", (0, 0.6, 1.0), (0, 0.95, 0.6), parent="Body"))
    for leg, x, y, parent in (("FL", 1, -0.6, "Chest"), ("FR", -1, -0.6, "Chest"), ("BL", 1, 0.6, "Body"),
                              ("BR", -1, 0.6, "Body")):
        bones += rig.chain([f"Leg{leg}_Upper", f"Leg{leg}_Lower", f"Leg{leg}_Foot"],
                           [(0.18 * x, y, 0.9), (0.18 * x, y, 0.5), (0.18 * x, y, 0.1), (0.18 * x, y - 0.02, 0)],
                           parent=parent)
    return bones


def humanoid(name="Humanoid"):
    return rig.armature(name, humanoid_bones())


def quadruped(name="Quadruped"):
    return rig.armature(name, quadruped_bones())


def walk(arm, name="walk", loop=True, length=24):
    """A walk in place on a humanoid(): hips bob twice a cycle, legs and arms swing in opposition, knees bend on the
    back swing. Keys frames 1..length+1 every length/4 frames, the last pose equal to the first. Test clip for
    retargeting and the animation checks; returns the action."""
    from math import pi, sin

    def keys(amplitude, phase=0.0, bend=0.0):
        out = []
        for i in range(5):
            angle = 2 * pi * i / 4 + phase
            x = amplitude * sin(angle) + bend * max(0.0, sin(angle + pi / 2))
            out.append((1 + i * length // 4, {"rotation": (x, 0, 0)}))
        return out

    table = {"Hips": [(1 + i * length // 4, {"location": (0, 0.02 * abs(sin(pi * i / 2)), 0)}) for i in range(5)]}
    for side, sign in (("Left", 1), ("Right", -1)):
        phase = 0.0 if sign > 0 else pi
        table[f"{side}UpLeg"] = keys(0.45, phase)
        table[f"{side}Leg"] = keys(0.0, phase, bend=-0.6)
        table[f"{side}Arm"] = keys(0.3, phase + pi)
    return anim.clip(arm, name, table, loop=loop)


def export_humanoid(path=ROOT / "asset" / "examples" / "out" / "humanoid.glb"):
    """A new humanoid() with walk() on an NLA track, exported as a GLB (armature and clips, no mesh)."""
    arm = humanoid()
    walk(arm)
    return export.gltf(path, [arm], export_animations=True, export_animation_mode="NLA_TRACKS")


def main():
    reset_scene()
    report = {}
    for kind, build in (("humanoid", humanoid), ("quadruped", quadruped)):
        arm = build()
        report[f"{kind}: contract"] = validate.rig_contract_issues(arm, kind)
        report[f"{kind}: bones"] = validate.bone_issues(arm)
    print(f"wrote {export_humanoid()}")
    for check, issues in report.items():
        print(f"{check}: {'ok' if not issues else issues}")
    return 0 if validate.passed(report) else 1


if __name__ == "__main__":
    sys.exit(main())
