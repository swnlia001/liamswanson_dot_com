"""Draws the front of models/heart.json as images/heart.svg. See README.md.

Uses the same camera as js/heart.js, so the two line up.
"""
import json
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
WIDTH, HEIGHT, DISTANCE = 640, 740, 2600  # VIEW in js/heart.js
DETAIL = 3  # pixels per unit when working out what is hidden

model = json.loads((ROOT / "models" / "heart.json").read_text())


def project(values):
    p = np.array(values).reshape(-1, 3) / model["scale"]
    w = 1 - p[:, 2] / DISTANCE
    return np.c_[WIDTH / 2 + p[:, 0] / w, HEIGHT / 2 + p[:, 1] / w, p[:, 2] / w]


def facing(triangles):
    """True for triangles whose outer side faces the viewer (y points down)."""
    e, f = triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0]
    return e[:, 0] * f[:, 1] - e[:, 1] * f[:, 0] > 0


corners = project(model["v"])
faces = np.array(model["t"]).reshape(-1, 3)
triangles = corners[faces]
front = facing(triangles)
arteries = project(model["av"])[np.array(model["at"]).reshape(-1, 3)]

# Depth map, to leave out what cannot be seen.
depth = np.full((HEIGHT * DETAIL, WIDTH * DETAIL), -1e9)
owner = np.full(depth.shape, -1)


def cover(triangle, number):
    x, y, z = triangle[:, 0] * DETAIL, triangle[:, 1] * DETAIL, triangle[:, 2]
    x0, x1 = int(max(x.min(), 0)), int(min(x.max() + 1, depth.shape[1] - 1))
    y0, y1 = int(max(y.min(), 0)), int(min(y.max() + 1, depth.shape[0] - 1))
    X, Y = np.meshgrid(np.arange(x0, x1 + 1) + .5, np.arange(y0, y1 + 1) + .5)
    area = (y[1] - y[2]) * (x[0] - x[2]) + (x[2] - x[1]) * (y[0] - y[2])
    if abs(area) < 1e-9:
        return
    a = ((y[1] - y[2]) * (X - x[2]) + (x[2] - x[1]) * (Y - y[2])) / area
    b = ((y[2] - y[0]) * (X - x[2]) + (x[0] - x[2]) * (Y - y[2])) / area
    c = 1 - a - b
    here = a * z[0] + b * z[1] + c * z[2]
    window = np.s_[y0:y1 + 1, x0:x1 + 1]
    inside = (a >= 0) & (b >= 0) & (c >= 0) & (here > depth[window])
    depth[window][inside] = here[inside]
    owner[window][inside] = number


for i in np.where(front)[0]:
    cover(triangles[i], i)
front_arteries = np.where(facing(arteries))[0]
for i in front_arteries:
    cover(arteries[i], len(faces) + i)
visible = set(np.unique(owner).tolist())

# Outlines: vessel rims, and edges where the surface turns away.
shared = {}
for i, f in enumerate(faces.tolist()):
    for j in range(3):
        shared.setdefault(tuple(sorted((f[j], f[(j + 1) % 3]))), []).append(i)
rim = set(map(tuple, np.array(model["rim"]).reshape(-1, 2).tolist()))


def at(p):
    return f"{p[0]:.0f} {p[1]:.0f}"


pieces = []  # drawn from back to front
for i in np.where(front)[0]:
    if i not in visible:
        continue
    f, outline = faces[i].tolist(), ""
    for j in range(3):
        edge = tuple(sorted((f[j], f[(j + 1) % 3])))
        if edge in rim or not all(front[k] for k in shared[edge]):
            outline += f"M{at(corners[edge[0]])}L{at(corners[edge[1]])}"
    shape = f'<path d="M{"L".join(at(p) for p in triangles[i])}Z"/>'
    pieces.append((triangles[i][:, 2].mean(), shape + (f'<path class="i" d="{outline}"/>' if outline else "")))
pieces.sort(key=lambda piece: piece[0])

artery_path = "".join("M" + "L".join(f"{p[0]:.1f} {p[1]:.1f}" for p in arteries[i]) + "Z"
                      for i in front_arteries if len(faces) + i in visible)
dots = "".join(f"M{at(corners[n])}h0" for n in model["nodes"]
               if depth[int(corners[n][1] * DETAIL), int(corners[n][0] * DETAIL)] <= corners[n][2] + 6)

shapes = "\n".join(shape for _, shape in pieces)
(ROOT / "images" / "heart.svg").write_text(f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {HEIGHT}" width="{WIDTH}" height="{HEIGHT}">
  <!-- Front view of models/heart.json, shown when js/heart.js cannot run. Made by tools/heart/still.py. An illustration, not a medical reference. -->
  <style>
    path {{ fill: #f5f1e3; stroke: #45566b; stroke-opacity: 0.7; stroke-width: 1; stroke-linejoin: round; }}
    .i {{ fill: none; stroke: #1b2a41; stroke-opacity: 1; stroke-width: 2.4; stroke-linecap: round; }}
    .n {{ fill: none; stroke: #1b2a41; stroke-opacity: 1; stroke-width: 4.4; stroke-linecap: round; }}
    .a {{ fill: #1b2a41; stroke: none; }}
  </style>
{shapes}
<path class="a" d="{artery_path}"/>
<path class="n" d="{dots}"/>
</svg>
''')
print(f"heart.svg: {len(pieces)} visible triangles")
