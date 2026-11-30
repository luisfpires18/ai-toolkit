"""Animation contract checks: required clips, loop seam, root motion, foot slide. All limits come from
contracts/animations/<type>.json; none are in this file."""
import json
from math import degrees
from pathlib import Path

import bpy
from mathutils import Vector

ANIMATION_CONTRACTS = Path(__file__).resolve().parents[1] / "contracts" / "animations"
AXES = {"X": (1, 0, 0), "Y": (0, 1, 0), "Z": (0, 0, 1)}


def animation_contract(type):
    """The contract dict in contracts/animations/<type>.json: fps, root bone, foot bones, thresholds, required clip
    names and per-clip loop and root motion ({"root_motion": "in_place"} or {"root_motion": "root_motion", "axis": "-Y"})."""
    path = ANIMATION_CONTRACTS / f"{type}.json"
    if not path.is_file():
        raise ValueError(f"no animation contract {type!r}; known: {sorted(p.stem for p in ANIMATION_CONTRACTS.glob('*.json'))}")
    return json.loads(path.read_text(encoding="utf-8"))


def _sample(arm, action):
    """(frames, [{bone: world matrix}] per frame) with only action applied."""
    from .. import anim

    frames = anim.frames(action)
    out = []
    with anim.solo(arm, action) as scene:
        for frame in frames:
            scene.frame_set(frame)
            out.append({p.name: arm.matrix_world @ p.matrix for p in arm.pose.bones})
    return frames, out


def _seam(first, last, shift):
    """(largest bone head distance in metres, largest bone rotation difference in degrees) between two poses, with
    the last one moved back by shift (the root's travel in a root motion clip, which the engine carries on)."""
    metres = max((first[b].translation - last[b].translation + shift).length for b in first)
    angle = max(degrees(first[b].to_quaternion().rotation_difference(last[b].to_quaternion()).angle) for b in first)
    return metres, angle


def _root(poses, root, spec, limits):
    """(metres of root travel along the axis for a root motion clip or from the start for an in place one, issue)."""
    path = [p[root].translation for p in poses]
    if spec["root_motion"] == "in_place":
        drift = max((Vector((p.x - path[0].x, p.y - path[0].y, 0))).length for p in path)
        return drift, (f"in place clip's root moves {drift:.3f} m (limit {limits['in_place_travel_m']} m)"
                       if drift > limits["in_place_travel_m"] else None)
    sign = -1 if spec["axis"].startswith("-") else 1
    axis = Vector(AXES[spec["axis"].lstrip("+-").upper()]) * sign
    travel = path[-1] - path[0]
    along = travel.dot(axis)
    off = Vector((travel.x, travel.y, 0)) - axis * along
    off = Vector((off.x, off.y, 0)).length
    if along < limits["root_motion_min_m"]:
        return along, f"root motion clip's root travels {along:.3f} m along {spec['axis']} (needs {limits['root_motion_min_m']} m)"
    if off > limits["root_motion_off_axis_m"]:
        return along, f"root motion clip's root drifts {off:.3f} m off {spec['axis']} (limit {limits['root_motion_off_axis_m']} m)"
    return along, None


def _slide(arm, poses, feet, spec, limits):
    """(worst planted foot slide in metres, its foot). A foot is planted while its tail is within the contact height
    of its own lowest point in the clip;
    in place clips expect it to move at constant speed (the ground runs under a still character), root motion
    clips expect it not to move. Slide is the largest distance from that expectation."""
    worst, who = 0.0, None
    for foot in feet:
        length = arm.pose.bones[foot].length
        tails = [(p[foot] @ Vector((0, length, 0))) for p in poses]
        floor = min(t.z for t in tails)  # the foot's own lowest point in the clip, so the rig's height does not matter
        for run in _contacts(tails, floor + limits["foot_contact_height_m"]):
            pts = [Vector(tails[i][:2]) for i in run]
            mean, mid = sum(pts, Vector((0, 0))) / len(pts), (len(pts) - 1) / 2
            speed = sum(((k - mid) * p for k, p in enumerate(pts)), Vector((0, 0))) / sum((k - mid) ** 2 for k in range(len(pts)))
            for k, i in enumerate(run):
                expected = mean + speed * (k - mid) if spec["root_motion"] == "in_place" else pts[0]
                gap = (pts[k] - expected).length
                if gap > worst:
                    worst, who = gap, foot
    return worst, who


def _contacts(tails, height):
    """Runs (lists of frame indices, two or more) in which the tail is at or under height."""
    runs, run = [], []
    for i, tail in enumerate([*tails, None]):
        if tail is not None and tail.z <= height:
            run.append(i)
            continue
        if len(run) > 1:
            runs.append(run)
        run = []
    return runs


def animation_report(arm, type):
    """Check arm's clips (NLA strips) against contracts/animations/<type>.json. Returns {"type", "fps", "thresholds",
    "clips": {name: metrics}, "issues": [str]}; each issue names its clip. Checks: a required clip is missing, the
    scene frame rate, loop seam (pose difference between the first and last frame, clips the contract loops),
    root motion (in place: no travel; root motion: travel along the stated axis) and foot slide with its distance.
    The loop flag of an imported glTF clip is not stored in the file, so the contract decides what loops."""
    from .. import anim

    contract = animation_contract(type)
    limits = contract["thresholds"]
    clips = {a.name: a for a in anim.clips(arm)}
    issues = [f"missing required clip {n!r}" for n in contract["required"] if n not in clips]
    fps = bpy.context.scene.render.fps
    if fps != contract["fps"]:
        issues.append(f"scene frame rate is {fps} fps, the {type} contract wants {contract['fps']}")
    bones = [contract["root"], *contract["feet"]]
    absent = [b for b in bones if b not in arm.pose.bones]
    if absent:
        issues.append(f"{arm.name} has no bone {absent} that the {type} animation contract needs")
        clips = {}
    report = {"type": type, "fps": fps, "thresholds": limits, "clips": {}, "issues": issues}
    for name, action in clips.items():
        spec = contract["clips"].get(name, contract["default_clip"])
        frames, poses = _sample(arm, action)
        metrics = report["clips"][name] = {"frames": [frames[0], frames[-1]], "loop": spec["loop"],
                                           "root_motion": spec["root_motion"]}
        if spec["loop"]:
            root = [p[contract["root"]].translation for p in (poses[0], poses[-1])]
            shift = Vector((root[1].x - root[0].x, root[1].y - root[0].y, 0)) if spec["root_motion"] != "in_place" else Vector()
            metres, degrees_ = _seam(poses[0], poses[-1], shift)
            metrics["seam_m"], metrics["seam_deg"] = round(metres, 5), round(degrees_, 4)
            if metres > limits["loop_seam_m"] or degrees_ > limits["loop_seam_deg"]:
                issues.append(f"clip {name}: loop seam, last frame differs from the first by {metres * 100:.1f} cm and "
                              f"{degrees_:.1f} degrees (limits {limits['loop_seam_m'] * 100:g} cm, {limits['loop_seam_deg']:g} degrees)")
        travel, issue = _root(poses, contract["root"], spec, limits)
        metrics["root_travel_m"] = round(travel, 5)
        if issue:
            issues.append(f"clip {name}: {issue}")
        slide, foot = _slide(arm, poses, contract["feet"], spec, limits)
        metrics["foot_slide_m"] = round(slide, 5)
        if slide > limits["foot_slide_m"]:
            issues.append(f"clip {name}: foot slide, {foot} moves {slide * 100:.1f} cm while planted (limit {limits['foot_slide_m'] * 100:g} cm)")
    return report
