"""Builds the 3D heart and writes models/heart.json. See README.md.

Coordinates: x to the viewer's right, y down, z towards the viewer.
"""
import json
from collections import Counter
from pathlib import Path

import mmgpy
import numpy as np
import trimesh
from scipy.spatial import cKDTree
from skimage.measure import marching_cubes

OUTPUT = Path(__file__).resolve().parents[2] / "models" / "heart.json"

# ---------- Shape settings ----------

CENTRE = np.array([316, 349, -40.0])  # the model turns about a vertical line through here

# Vessels: points along the middle of each one, as (x, y, z, radius). The last
# point is the open end. "Left" and "right" are the viewer's.
VESSELS = {
    "aorta": [(318, 390, 10, 40), (276, 300, 22, 42), (260, 215, 8, 40), (290, 146, -28, 38), (356, 124, -74, 36),
              (424, 152, -122, 33), (456, 222, -164, 30), (462, 330, -190, 28), (458, 470, -196, 27)],
    "arch branch 1": [(272, 150, -22, 18), (248, 82, -18, 18), (220, 10, -14, 17)],
    "arch branch 2": [(326, 124, -52, 13.5), (324, 62, -54, 13), (318, -6, -54, 13)],
    "arch branch 3": [(382, 130, -88, 14), (396, 72, -94, 14), (412, 8, -100, 14)],
    "pulmonary trunk": [(300, 420, 96, 44), (326, 340, 108, 42), (352, 270, 84, 39), (390, 222, 34, 34),
                        (440, 200, -20, 28), (505, 188, -52, 24), (566, 182, -70, 22)],
    "pulmonary branch": [(400, 222, 10, 26), (340, 222, -46, 24), (250, 216, -66, 23), (150, 204, -62, 22), (40, 186, -58, 20)],
    "upper vena cava": [(178, 330, -10, 31), (172, 220, -6, 28), (166, 130, -8, 27), (162, 62, -10, 27)],
    "lower vena cava": [(168, 430, -46, 30), (158, 510, -56, 28), (150, 590, -60, 27)],
    "right vein 1": [(410, 320, -120, 24), (500, 268, -134, 18), (596, 238, -138, 16)],
    "right vein 2": [(410, 350, -120, 24), (510, 330, -138, 18), (602, 322, -142, 16)],
    "left vein 1": [(270, 300, -120, 24), (140, 268, -126, 17), (28, 254, -124, 15)],
    "left vein 2": [(270, 340, -120, 24), (140, 326, -132, 17), (24, 328, -134, 15)],
}
VEINS = ["right vein 1", "right vein 2", "left vein 1", "left vein 2"]

# Ventricles, in the same form as the vessels.
LEFT_VENTRICLE = [(430, 390, -24, 118), (446, 480, -8, 108), (446, 570, 14, 82), (434, 640, 30, 52), (424, 668, 34, 34)]
RIGHT_VENTRICLE = [(276, 404, 30, 88), (290, 470, 46, 88), (340, 560, 52, 72), (396, 630, 46, 44)]

# Rounded parts: centre, radii, tilt in degrees.
BASE = (330, 372, -10), (140, 70, 112), 8
RIGHT_ATRIUM = (172, 372, 4), (78, 116, 86), -8
RIGHT_AURICLE = (214, 300, 58), (48, 34, 34), -30
LEFT_ATRIUM = (338, 322, -112), (120, 76, 66), 4
LEFT_AURICLE = (484, 322, 8), (44, 50, 34), -25

# Coronary arteries, laid on to the surface: +1 for the front or -1 for the
# back, (x, y) points, then the radius at the start and end.
CORONARIES = [
    (1, [(392, 318), (400, 392), (394, 470), (404, 560), (420, 640)], 5.5, 2.2),
    (1, [(400, 410), (446, 452), (474, 520), (480, 570)], 3.6, 1.5),
    (1, [(398, 500), (440, 560), (454, 610)], 3.2, 1.5),
    (1, [(396, 450), (350, 486), (330, 540)], 3, 1.3),
    (1, [(238, 330), (214, 388), (208, 456), (236, 536), (296, 606)], 5.5, 2),
    (1, [(209, 440), (262, 470), (300, 520)], 3.2, 1.4),
    (1, [(232, 530), (288, 548), (330, 592)], 3, 1.3),
    (1, [(446, 330), (492, 384), (518, 450), (514, 530)], 4, 1.6),
    (-1, [(500, 400), (430, 408), (340, 412), (262, 420)], 4.6, 3),
    (-1, [(340, 412), (362, 490), (392, 570), (420, 640)], 4.6, 1.8),
    (-1, [(440, 408), (470, 480), (470, 560)], 3.4, 1.5),
    (-1, [(360, 486), (312, 520), (300, 560)], 3, 1.3),
]

BODY_TRIANGLE = 39.0      # triangle size on the chambers
APEX_TRIANGLE = 38.0      # and towards the tip
VESSEL_TRIANGLE = 14, 31  # smallest and largest on the vessels
NODE_SHARE = 0.42         # share of corners marked with a dot

# ---------- Solid shape, as distances from its surface on a 3D grid ----------

STEP = 4.0
LOW, HIGH = np.array([-10, -30, -270.0]), np.array([650, 740, 220.0])
FAR = 1e3

grid = np.stack(np.meshgrid(*[np.arange(a, b, STEP) for a, b in zip(LOW, HIGH)], indexing="ij"), -1)
grid_shape, grid = grid.shape[:3], grid.reshape(-1, 3)


def spline(points, n=160):
    """Smooth curve through the points."""
    p = np.array([points[0], *points, points[-1]], float)
    parts = len(points) - 1
    out = []
    for i in range(parts):
        a, b, c, d = p[i:i + 4]
        t = np.linspace(0, 1, n // parts, endpoint=False)[:, None]
        out.append(.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t**2 + (3 * b - a - 3 * c + d) * t**3))
    return np.vstack(out + [p[-1][None]])


def tube(points):
    p = spline(points)
    distance = np.full(len(grid), FAR)
    reach = p[:, 3].max() + 45
    near = np.all((grid > p[:, :3].min(0) - reach) & (grid < p[:, :3].max(0) + reach), 1)
    k, i = cKDTree(p[:, :3]).query(grid[near])
    distance[near] = k - p[i, 3]
    return distance


def ellipsoid(centre, radii, tilt):
    q = grid - np.array(centre)
    a = np.radians(tilt)
    x = q[:, 0] * np.cos(a) + q[:, 1] * np.sin(a)
    y = -q[:, 0] * np.sin(a) + q[:, 1] * np.cos(a)
    q = np.stack([x, y, q[:, 2]], 1) / np.array(radii)
    return (np.linalg.norm(q, axis=1) - 1) * min(radii)


def blend(softness, first, *others):
    """Joins shapes, rounding the creases between them."""
    for other in others:
        h = np.clip(.5 + .5 * (other - first) / softness, 0, 1)
        first = other + (first - other) * h - softness * h * (1 - h)
    return first


def along_and_across(points, end, direction):
    """Distance past a vessel's end, and distance from its middle line."""
    q = points - end
    along = q @ direction
    return along, np.linalg.norm(q - along[:, None] * direction, axis=1)


def largest_piece(mesh):
    return max(mesh.split(only_watertight=False), key=lambda piece: len(piece.faces))


def open_edges(mesh):
    return mesh.edges[trimesh.grouping.group_rows(mesh.edges_sorted, require_count=1)]


vessel = {name: tube(points) for name, points in VESSELS.items()}
ventricles = blend(26, tube(LEFT_VENTRICLE), tube(RIGHT_VENTRICLE), ellipsoid(*BASE))
left_atrium = blend(14, ellipsoid(*LEFT_ATRIUM), ellipsoid(*LEFT_AURICLE), *[vessel[v] for v in VEINS])
heart = blend(9, ventricles, ellipsoid(*RIGHT_ATRIUM), left_atrium)
heart = blend(10, heart, ellipsoid(*RIGHT_AURICLE), vessel["upper vena cava"], vessel["lower vena cava"])
aorta = blend(9, vessel["aorta"], *[vessel[f"arch branch {i}"] for i in (1, 2, 3)])
pulmonary = blend(9, vessel["pulmonary trunk"], vessel["pulmonary branch"])
solid = blend(5, blend(12, heart, pulmonary), aorta)

ends = []  # position, direction and radius of each open vessel end
for points in VESSELS.values():
    p = spline(points)
    end, radius = p[-9, :3], p[-9, 3]
    direction = p[-1, :3] - p[-14, :3]
    direction /= np.linalg.norm(direction)
    ends.append((end, direction, radius))
    along, across = along_and_across(grid, end, direction)
    m = (across < radius + 10) & (along > 0) & (along < 90)
    solid[m] = np.maximum(solid[m], along[m] - radius * .8)

# ---------- Fine surface, with the vessel ends cut open ----------

points, faces, _, _ = marching_cubes(np.minimum(solid, 60).reshape(grid_shape), 0, spacing=(STEP,) * 3)
fine = largest_piece(trimesh.Trimesh(points + LOW, faces))
trimesh.smoothing.filter_taubin(fine, iterations=8)

keep = np.ones(len(fine.faces), bool)
for end, direction, radius in ends:
    along, across = along_and_across(fine.triangles_center, end, direction)
    keep &= ~((across < radius + 9) & (along > 0) & (along < 60))
fine.update_faces(keep)
fine.remove_unreferenced_vertices()
fine = largest_piece(fine)

points = np.array(fine.vertices)
for i in np.unique(open_edges(fine)):  # make each cut a clean circle
    end, direction, radius = min(ends, key=lambda e: np.linalg.norm(points[i] - e[0]))
    q = points[i] - end
    q = q - direction * (q @ direction)
    points[i] = end + q / np.linalg.norm(q) * radius
fine = trimesh.Trimesh(points, fine.faces, process=False)

# ---------- Coarse triangles: small on thin vessels, large on the chambers ----------

points = fine.vertices
gap, radius_here = np.full(len(points), FAR), np.full(len(points), 40.0)
for path in VESSELS.values():
    p = spline(path)
    k, i = cKDTree(p[:, :3]).query(points)
    closer = (k - p[i, 3]) < gap
    gap[closer] = (k - p[i, 3])[closer]
    radius_here[closer] = p[i, 3][closer]
size = np.where(points[:, 1] > 470, APEX_TRIANGLE, BODY_TRIANGLE)
size = np.where(gap < 6, np.clip(radius_here * .72 + 4, *VESSEL_TRIANGLE), size)
neighbours = fine.vertex_neighbors
for _ in range(10):
    size = np.array([size[n].mean() for n in neighbours])

remesher = mmgpy.MmgMeshS()
remesher.set_mesh_size(vertices=len(points), triangles=len(fine.faces))
remesher.set_vertices(np.array(points, float))
remesher.set_triangles(np.array(fine.faces, np.int32))
remesher.set_field("metric", size[:, None].astype(float))
remesher.remesh(hausd=40.0, hgrad=1.6, ar=179.0, verbose=-1)
faces = remesher.get_triangles()
coarse = trimesh.Trimesh(remesher.get_vertices(), faces - (1 if faces.min() == 1 else 0), process=False)
coarse.fix_normals()

# ---------- Give each vessel end a wall and a hollow ----------

uses = Counter(tuple(sorted(e)) for e in coarse.edges)
after = {a: b for a, b in coarse.edges if uses[tuple(sorted((a, b)))] == 1}
loops, seen = [], set()
for start in list(after):
    if start in seen:
        continue
    loop = [start]
    seen.add(start)
    while after[loop[-1]] not in seen:
        loop.append(after[loop[-1]])
        seen.add(loop[-1])
    loops.append(loop)
assert len(loops) == len(ends), f"{len(loops)} openings for {len(ends)} vessels"

points = [*map(np.array, coarse.vertices)]
faces = [tuple(f) for f in coarse.faces]
rim, no_dots = set(), set()
for end, direction, radius in ends:
    loop = min(loops, key=lambda l: np.linalg.norm(np.mean([points[i] for i in l], 0) - end))
    middle, n = np.mean([points[i] for i in loop], 0), len(loop)
    u = np.cross(direction, [0, 0, 1.0])
    u /= np.linalg.norm(u)
    w = np.cross(direction, u)
    # Space the corners more evenly around the circle.
    angles = np.unwrap([np.arctan2((points[i] - middle) @ w, (points[i] - middle) @ u) for i in loop])
    way = np.sign(angles[-1] - angles[0])
    even = angles.mean() + way * 2 * np.pi / n * (np.arange(n) - (n - 1) / 2)
    circle = [np.cos(a) * u + np.sin(a) * w for a in .4 * angles + .6 * even]

    for i, c in zip(loop, circle):
        points[i] = end + radius * c
    rings = [loop]
    for share, depth in ((.74, 0), (.7, -1.1 * radius)):  # inner edge, then the bottom of the hollow
        rings.append(list(range(len(points), len(points) + n)))
        points += [end + direction * depth + share * radius * c for c in circle]
    points.append(end - direction * 1.1 * radius)
    bottom = len(points) - 1
    for a, b in zip(rings, rings[1:]):
        for i in range(n):
            j = (i + 1) % n
            faces += [(a[j], a[i], b[i]), (a[j], b[i], b[j])]
    faces += [(rings[-1][(i + 1) % n], rings[-1][i], bottom) for i in range(n)]
    for ring in rings[:2]:
        rim |= {tuple(sorted((ring[i], ring[(i + 1) % n]))) for i in range(n)}
    no_dots |= set(loop)
points, faces = np.array(points), np.array(faces)

# ---------- Coronary arteries: thin five-sided tubes resting on the surface ----------

SIDES = 5
path = spline(VESSELS["aorta"], 400)
k, i = cKDTree(path[:, :3]).query(coarse.triangles_center)
behind = (k < path[i, 3] + 9) & (coarse.triangles_center[:, 2] < -60)  # skip the aorta behind the heart
surface = trimesh.Trimesh(coarse.vertices, coarse.faces[~behind], process=False)

artery_points, artery_faces = [], []
for side, path, start_radius, end_radius in CORONARIES:
    p = spline([(*q, 0) for q in path], 64)[:, :2]
    origins = np.c_[p, np.full(len(p), side * 400.0)]
    hits, rays, _ = surface.ray.intersects_location(origins, np.tile([0, 0, -side * 1.0], (len(p), 1)), multiple_hits=False)
    z = np.full(len(p), np.nan)
    z[rays] = hits[:, 2]
    p = np.c_[p, z][~np.isnan(z)]
    for _ in range(3):
        p[1:-1, 2] = (p[:-2, 2] + 2 * p[1:-1, 2] + p[2:, 2]) / 4
    length = np.r_[0, np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))]
    stops = np.linspace(0, length[-1], max(5, int(length[-1] / 15)))
    p = np.stack([np.interp(stops, length, p[:, i]) for i in range(3)], 1)
    on_surface, _, triangle = trimesh.proximity.closest_point(surface, p)
    along = np.gradient(p, axis=0)
    along /= np.linalg.norm(along, axis=1)[:, None]
    first = len(artery_points)
    for i in range(len(p)):
        radius = start_radius + (end_radius - start_radius) * i / (len(p) - 1)
        up = surface.face_normals[triangle[i]]
        up = up - along[i] * (up @ along[i])
        up /= np.linalg.norm(up)
        across = np.cross(along[i], up)
        for a in 2 * np.pi * np.arange(SIDES) / SIDES:
            artery_points.append(on_surface[i] + up * (1.2 + radius * .35) + radius * (np.cos(a) * up + np.sin(a) * across))
    for i in range(len(p) - 1):
        for j in range(SIDES):
            a, b = first + i * SIDES + j, first + i * SIDES + (j + 1) % SIDES
            artery_faces += [(a, b, a + SIDES), (b, b + SIDES, a + SIDES)]

# ---------- Save ----------

SCALE = 4  # stored as whole numbers, in quarter units
candidates = [i for i in range(len(coarse.vertices)) if i not in no_dots]
dots = np.random.default_rng(3).choice(candidates, int(len(candidates) * NODE_SHARE), replace=False)


def whole(values):
    return np.rint((np.array(values) - CENTRE) * SCALE).astype(int).ravel().tolist()


OUTPUT.write_text(json.dumps({
    "scale": SCALE,
    "v": whole(points), "t": faces.ravel().tolist(),
    "rim": np.array(sorted(rim)).ravel().tolist(),
    "nodes": sorted(dots.tolist()),
    "av": whole(artery_points), "at": np.array(artery_faces).ravel().tolist(),
}, separators=(",", ":")))
print(f"{OUTPUT.name}: {len(faces)} triangles, {len(artery_faces)} in the arteries")
