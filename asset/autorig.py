"""Free humanoid auto-rig: the 24-bone humanoid contract skeleton placed from mesh landmarks, at no credit cost.
Skin weights (preflight, bone heat, donor transfer) are in autorig_weights.py and re-exported here.

place(mesh) reads only the mesh's world-space vertices and edges and returns a new armature whose bone names, parents
and rest roll (0) are those of asset/contracts/rigs/humanoid.json, so it passes validate.rig_contract_issues(arm,
"humanoid"). Joints come from the bounds and from cross-sections: the points where mesh edges cross a plane, split
into runs along one axis wherever two neighbouring points are more than GAP x the height H apart.

Heuristics, in order:
- legs and pelvis: horizontal sections from the bottom up; the legs are two X runs, the crotch is the first height
  where they merge into one. Hip joints sit HIP_RISE of the crotch-to-neck span above the crotch, at each leg's centre.
- feet and toes: per leg, the Y run of the lowest section is the foot; the ankle is the first height where the leg's
  Y run is under ANKLE x the foot length; the toe tip is the foot's lowest Y (the front, facing -Y), and a foot
  reaching farther behind the ankle than in front of it means the figure faces +Y.
- arms: T-pose means the X extent is at least T_POSE x H. The arm height is the mean Z of the vertices in the outer
  ARM_TIP x H of each side. Vertical sections walk inward from the tip; the shoulder joint is the first X where the
  Z run through the arm is over SHOULDER x the median arm thickness so far (the torso). Elbow and wrist sit at ELBOW
  and WRIST of the shoulder-to-tip span; the clavicle bone starts at CLAVICLE of the shoulder's distance from centre.
- neck and head: the neck base is the first height above the arms where the section through the centre is under
  NECK x the torso width; the head base is the first height above it where the section widens past HEAD x the
  narrowest neck section (else HEAD_FALLBACK of the neck-to-top span); head_end ends at the top.
Limits: T-pose only, facing -Y, +Z up, left on +X, modifiers applied, one figure. Arms down, legs fused, feet pointing
+Y or no two legs raise ValueError naming the landmark. Knee, elbow and wrist along the limb are proportions of the
example humanoid (examples/rigs.py), not read from the mesh. Tested on Blender 5.2.3 (README.md).
"""
import numpy as np

from . import rig
from .autorig_weights import MAX_UNWEIGHTED, preflight, unweighted, weigh  # noqa: F401 (re-exported)

GAP = 0.02
STEP = 0.005  # section spacing, x H
HIP_RISE, ANKLE, T_POSE, ARM_TIP, SHOULDER = 0.1, 0.6, 0.6, 0.05, 2.0
ELBOW, WRIST, CLAVICLE, NECK, HEAD, HEAD_FALLBACK = 0.43, 0.83, 0.2, 0.6, 1.3, 0.3
SPINE = (0.2, 0.46, 0.7)  # Spine02, Spine01, Spine heads along the hip-to-neck span (examples/rigs.py)


def _geometry(mesh):
    data = mesh.data
    co = np.empty(len(data.vertices) * 3)
    data.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    m = np.array(mesh.matrix_world)
    co = co @ m[:3, :3].T + m[:3, 3]
    edges = np.empty(len(data.edges) * 2, dtype=np.int64)
    data.edges.foreach_get("vertices", edges)
    return co, edges.reshape(-1, 2)


class _Sections:
    def __init__(self, mesh):
        self.co, edges = _geometry(mesh)
        if not len(edges):
            raise ValueError(f"{mesh.name} has no edges to measure")
        self.a, self.b = self.co[edges[:, 0]], self.co[edges[:, 1]]
        self.lo, self.hi = self.co.min(axis=0), self.co.max(axis=0)
        self.height = self.hi[2] - self.lo[2]
        self.gap = GAP * self.height

    def points(self, axis, at, keep=None):
        """Points where edges cross the plane coordinate[axis] = at, optionally only those keep(points) is True for."""
        da, db = self.a[:, axis] - at, self.b[:, axis] - at
        crossing = (da < 0) != (db < 0)
        t = (da[crossing] / (da[crossing] - db[crossing]))[:, None]
        p = self.a[crossing] + (self.b[crossing] - self.a[crossing]) * t
        return p[keep(p)] if keep is not None and len(p) else p

    def runs(self, points, axis):
        """[(lo, hi)] of the runs of points along axis split at gaps over self.gap, low to high."""
        if not len(points):
            return []
        v = np.sort(points[:, axis])
        cuts = np.nonzero(np.diff(v) > self.gap)[0]
        starts, ends = np.r_[0, cuts + 1], np.r_[cuts, len(v) - 1]
        return [(v[s], v[e]) for s, e in zip(starts, ends)]

    def run_at(self, points, axis, value):
        """The run along axis that holds value (or the nearest one), as (lo, hi), or None without points."""
        runs = self.runs(points, axis)
        return min(runs, key=lambda r: 0 if r[0] <= value <= r[1] else min(abs(r[0] - value), abs(r[1] - value)),
                   default=None)

    def heights(self, start, stop):
        return np.arange(start, stop, STEP * self.height)


def _inside(points, axis, run):
    return points[(points[:, axis] >= run[0]) & (points[:, axis] <= run[1])]


def _centre(points):
    return (points.min(axis=0) + points.max(axis=0)) / 2


def _legs(s):
    """(crotch z, [left leg x, right leg x]) from the bottom-up horizontal sections."""
    seen_two = False
    for z in s.heights(s.lo[2] + STEP * s.height, s.lo[2] + 0.8 * s.height):
        runs = s.runs(s.points(2, z), 0)
        if len(runs) == 2:
            seen_two = True
        elif seen_two and len(runs) == 1:
            low = s.runs(s.points(2, (s.lo[2] + z) / 2), 0)
            if len(low) != 2:
                raise ValueError("legs: no two separate legs below the crotch")
            right, left = low
            return z, [(left[0] + left[1]) / 2, (right[0] + right[1]) / 2]
    raise ValueError("legs: no height where two legs merge into one body (legs fused or not standing)")


def _foot(s, leg_x, crotch):
    """(ankle point, toe tip point) of the leg whose centre is at leg_x."""
    def column(z):
        p = s.points(2, z)
        run = s.run_at(p, 0, leg_x)
        return _inside(p, 0, run) if run else p[:0]
    sole = s.lo[2] + STEP * s.height
    foot = column(sole)
    length = np.ptp(foot[:, 1]) if len(foot) else 0.0
    for z in s.heights(sole, crotch):
        leg = column(z)
        if len(leg) and np.ptp(leg[:, 1]) < ANKLE * length:
            x, y, _ = _centre(leg)
            ankle = np.array([x, y, z])
            near = s.co[(np.abs(s.co[:, 0] - x) < np.ptp(leg[:, 0])) & (s.co[:, 2] < z)]
            toe = np.array([x, near[:, 1].min(), s.lo[2]])
            if near[:, 1].max() - y > y - toe[1]:
                raise ValueError("feet: the toes point +Y; the figure must face -Y")
            return ankle, toe
    raise ValueError("feet: no ankle where the leg narrows above the foot")


def _arm(s, side):
    """(shoulder joint, tip x, arm z) of the arm on side +1 (left, +X) or -1 (right)."""
    tip = s.hi[0] if side > 0 else s.lo[0]
    outer = s.co[(s.co[:, 0] - tip) * side > -ARM_TIP * s.height]
    z = outer[:, 2].mean()
    thickness = []
    for k in range(1, int(abs(tip - (s.lo[0] + s.hi[0]) / 2) / (STEP * s.height))):
        x = tip - side * k * STEP * s.height
        p = s.points(0, x)
        run = s.run_at(p, 2, z)
        if run is None:
            continue
        if len(thickness) >= 5 and run[1] - run[0] > SHOULDER * np.median(thickness):
            centre = _centre(_inside(p, 2, run))
            return np.array([x, centre[1], z]), tip, z
        thickness.append(run[1] - run[0])
    raise ValueError("arms: no shoulder where the arm meets the torso")


def _width(s, z, cx):
    p = s.points(2, z)
    run = s.run_at(p, 0, cx)
    return (run[1] - run[0], _inside(p, 0, run)) if run else (0.0, p[:0])


def _head(s, arm_top, torso_width, cx):
    """(neck base z, head base z, head front y)."""
    neck_base = narrowest = None
    for z in s.heights(arm_top, s.hi[2]):
        width, _ = _width(s, z, cx)
        if neck_base is None:
            if width < NECK * torso_width:
                neck_base, narrowest = z, width
            continue
        narrowest = min(narrowest, width)
        if width > HEAD * narrowest:
            break
    else:
        if neck_base is None:
            raise ValueError("neck: the body does not narrow above the arms")
        z = neck_base + HEAD_FALLBACK * (s.hi[2] - neck_base)
    _, head = _width(s, (z + s.hi[2]) / 2, cx)
    return neck_base, z, head[:, 1].min()


def landmarks(mesh):
    """Joint positions (world space, metres) as {name: (x, y, z)}: hips, neck, head, head_top, head_front and per
    side (Left/Right prefix) hip, knee, ankle, toe, clavicle, shoulder, elbow, wrist, hand_tip. ValueError when a
    landmark is not found (module docstring)."""
    s = _Sections(mesh)
    crotch, leg_x = _legs(s)
    if s.hi[0] - s.lo[0] < T_POSE * s.height:
        raise ValueError(f"arms: X extent {s.hi[0] - s.lo[0]:.3f} m is under {T_POSE} x height; a T-pose is required")
    arms = {side: _arm(s, side) for side in (1, -1)}
    arm_z = (arms[1][2] + arms[-1][2]) / 2
    torso_z = (crotch + arm_z) / 2
    cx = (arms[1][0][0] + arms[-1][0][0]) / 2
    torso_width, torso = _width(s, torso_z, cx)
    cy = _centre(torso)[1]
    thickness = max((s.run_at(s.points(0, arms[side][0][0] + side * 0.05 * s.height), 2, arm_z) or (0, arm_z))[1]
                    - arm_z for side in (1, -1))
    neck, head, front = _head(s, arm_z + thickness, torso_width, cx)
    hip_z = crotch + HIP_RISE * (neck - crotch)
    marks = {"hips": (cx, cy, hip_z), "neck": (cx, cy, neck), "head": (cx, cy, head), "head_top": (cx, cy, s.hi[2]),
             "head_front": (cx, front, (head + s.hi[2]) / 2)}
    for side, name, x in ((1, "Left", leg_x[0]), (-1, "Right", leg_x[1])):
        ankle, toe = _foot(s, x, crotch)
        hip = np.array([x, cy, hip_z])
        knee_z = (hip_z + ankle[2]) / 2
        knee = _centre(_inside(s.points(2, knee_z), 0, s.run_at(s.points(2, knee_z), 0, x)))
        shoulder, tip, z = arms[side]
        span = tip - shoulder[0]
        marks.update({f"{name}{k}": tuple(float(c) for c in v) for k, v in (
            ("hip", hip), ("knee", (knee[0], knee[1], knee_z)), ("ankle", ankle), ("toe", toe),
            ("clavicle", (cx + CLAVICLE * (shoulder[0] - cx), shoulder[1], z)), ("shoulder", shoulder),
            ("elbow", (shoulder[0] + ELBOW * span, shoulder[1], z)), ("wrist", (shoulder[0] + WRIST * span,
                                                                              shoulder[1], z)),
            ("hand_tip", (tip, shoulder[1], z)))})
    return {k: tuple(float(c) for c in v) for k, v in marks.items()}


def bones(marks):
    """The contract's 24 bones as rig.bone() dicts from landmarks(); every rest roll 0, head_end and headfront
    non-deform, as in examples/rigs.py humanoid_bones()."""
    v = {k: np.array(p) for k, p in marks.items()}
    hips, neck = v["hips"], v["neck"]
    spine = [hips + f * (neck - hips) for f in SPINE]
    head_end = v["head"] + (1 - 0.23) * (v["head_top"] - v["head"])
    out = rig.chain(["Hips", "Spine02", "Spine01", "Spine", "neck", "Head"],
                    [hips, *spine, neck, v["head"], head_end])
    front = v["head_front"]
    out += [rig.bone("head_end", head_end, v["head_top"], parent="Head", connect=True, deform=False),
            rig.bone("headfront", front, front + (0, -0.03 * (v["head_top"][2] - hips[2]), 0), parent="Head",
                     deform=False)]
    for side in ("Left", "Right"):
        out += rig.chain([f"{side}Shoulder", f"{side}Arm", f"{side}ForeArm", f"{side}Hand"],
                         [v[f"{side}{k}"] for k in ("clavicle", "shoulder", "elbow", "wrist", "hand_tip")],
                         parent="Spine")
        ankle, toe = v[f"{side}ankle"], v[f"{side}toe"]
        ball = np.array([ankle[0], ankle[1] + 0.6 * (toe[1] - ankle[1]), toe[2] + 0.35 * (ankle[2] - toe[2])])
        tip = np.array([ankle[0], toe[1], toe[2] + 0.25 * (ankle[2] - toe[2])])
        out += rig.chain([f"{side}UpLeg", f"{side}Leg", f"{side}Foot", f"{side}ToeBase"],
                         [v[f"{side}hip"], v[f"{side}knee"], ankle, ball, tip], parent="Hips")
    return [{**b, "head": tuple(float(c) for c in b["head"]), "tail": tuple(float(c) for c in b["tail"])}
            for b in out]


def place(mesh, name="Rig", collection=None):
    """A new armature at the origin with the humanoid contract skeleton fitted to mesh (T-pose, facing -Y).
    Raises ValueError when a landmark is not found; the scene is unchanged then."""
    return rig.armature(name, bones(landmarks(mesh)), collection=collection)
