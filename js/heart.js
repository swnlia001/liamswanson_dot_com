// Turns the heart on the landing page: a wireframe model drawn with WebGL.
// images/heart.svg stays in place if WebGL2, or this script, is unavailable.

const SECONDS_PER_TURN = 45;
const VIEW = { width: 640, height: 740, distance: 2600 }; // model units; matches heart.svg

const PROJECT = `#version 300 es
uniform vec2 fit;    // model units to clip space
uniform vec2 pixel;  // size of one CSS pixel in clip space
uniform float angle;
vec3 turn(vec3 p) {
  float c = cos(angle), s = sin(angle);
  return vec3(c * p.x + s * p.z, p.y, c * p.z - s * p.x);
}
vec4 project(vec3 p) {
  p = turn(p);
  return vec4(p.x * fit.x, -p.y * fit.y, -p.z / 500.0, 1.0 - p.z / ${VIEW.distance}.0);
}`;

// Triangles filled with the page colour, with their edges drawn on top.
const MESH = [`${PROJECT}
in vec3 position;
in vec3 corner;
in vec3 rim;
out vec3 at;
flat out vec3 isRim;
void main() {
  at = corner;
  isRim = rim;
  gl_Position = project(position);
}`, `#version 300 es
precision highp float;
uniform vec3 page, line, ink;
uniform float ratio, weight; // device pixels per CSS pixel, line weight
in vec3 at;
flat in vec3 isRim;
out vec4 colour;
void main() {
  vec3 tall = 1.0 / max(fwidth(at), 1e-6) / ratio; // triangle's size in CSS pixels
  vec3 away = at * tall;                           // CSS pixels from each edge
  // Lines fade on triangles seen edge-on, which would otherwise merge into a dark patch.
  float room = smoothstep(1.0, 7.0, min(tall.x, min(tall.y, tall.z)));
  vec3 thin = 1.0 - smoothstep(weight * 0.5 - 0.3, weight * 0.5 + 0.5, away);
  vec3 thick = (1.0 - smoothstep(weight * 0.9 - 0.3, weight * 0.9 + 0.5, away)) * isRim;
  colour = vec4(mix(page, line, max(thin.x, max(thin.y, thin.z)) * 0.7 * room), 1.0);
  colour.rgb = mix(colour.rgb, ink, max(thick.x, max(thick.y, thick.z)));
}`];

// Outlines (the far side of the model, slightly enlarged) and arteries.
const SOLID = [`${PROJECT}
in vec3 position;
in vec3 normal;
uniform float grow; // CSS pixels
void main() {
  gl_Position = project(position);
  vec2 n = turn(normal).xy * vec2(1.0, -1.0);
  gl_Position.xy += n / max(length(n), 1e-4) * pixel * grow * gl_Position.w;
}`, `#version 300 es
precision highp float;
uniform vec3 ink;
out vec4 colour;
void main() { colour = vec4(ink, 1.0); }`];

const NODES = [`${PROJECT}
in vec3 position;
uniform float size; // device pixels
void main() {
  gl_Position = project(position);
  gl_Position.z -= 0.012 * gl_Position.w;
  gl_PointSize = size;
}`, `#version 300 es
precision highp float;
uniform vec3 ink;
uniform float size;
out vec4 colour;
void main() {
  float a = clamp((0.5 - length(gl_PointCoord - 0.5)) * size, 0.0, 1.0);
  if (a < 0.05) discard;
  colour = vec4(ink, a);
}`];

function buildModel(data) {
  const points = (list) => Float32Array.from(list, (n) => n / data.scale);
  const v = points(data.v);
  const at = (i) => v.subarray(i * 3, i * 3 + 3);
  const rims = new Set();
  for (let i = 0; i < data.rim.length; i += 2) rims.add(`${data.rim[i]},${data.rim[i + 1]}`);
  const isRim = (a, b) => (rims.has(a < b ? `${a},${b}` : `${b},${a}`) ? 1 : 0);

  const position = [], corner = [], rim = [];
  const normal = new Float32Array(v.length);
  for (let i = 0; i < data.t.length; i += 3) {
    const [a, b, c] = data.t.slice(i, i + 3);
    const [p, q, r] = [at(a), at(b), at(c)];
    const flags = [isRim(b, c), isRim(c, a), isRim(a, b)]; // the edge facing each corner
    position.push(...p, ...q, ...r);
    corner.push(1, 0, 0, 0, 1, 0, 0, 0, 1);
    rim.push(...flags, ...flags, ...flags);
    const e = [q[0] - p[0], q[1] - p[1], q[2] - p[2]];
    const f = [r[0] - p[0], r[1] - p[1], r[2] - p[2]];
    const n = [e[1] * f[2] - e[2] * f[1], e[2] * f[0] - e[0] * f[2], e[0] * f[1] - e[1] * f[0]];
    for (const k of [a, b, c]) for (let j = 0; j < 3; j++) normal[k * 3 + j] += n[j];
  }
  return {
    vertices: v, normal, triangles: Uint16Array.from(data.t),
    position: Float32Array.from(position), corner: Float32Array.from(corner), rim: Float32Array.from(rim),
    nodes: Uint16Array.from(data.nodes),
    arteries: points(data.av), arteryTriangles: Uint16Array.from(data.at),
  };
}

function createRenderer(canvas, model) {
  const gl = canvas.getContext("webgl2", { antialias: true, alpha: true });
  if (!gl) return null;

  const program = ([vertex, fragment]) => {
    const p = gl.createProgram();
    for (const [type, source] of [[gl.VERTEX_SHADER, vertex], [gl.FRAGMENT_SHADER, fragment]]) {
      const s = gl.createShader(type);
      gl.shaderSource(s, source);
      gl.compileShader(s);
      gl.attachShader(p, s);
    }
    gl.linkProgram(p);
    if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(p));
    const cache = {};
    return { p, at: (name) => (cache[name] ??= gl.getUniformLocation(p, name)) };
  };
  const shape = ({ p }, attributes, indices) => {
    const vao = gl.createVertexArray();
    gl.bindVertexArray(vao);
    for (const [name, data] of Object.entries(attributes)) {
      const place = gl.getAttribLocation(p, name);
      gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
      gl.bufferData(gl.ARRAY_BUFFER, data, gl.STATIC_DRAW);
      gl.enableVertexAttribArray(place);
      gl.vertexAttribPointer(place, 3, gl.FLOAT, false, 0, 0);
    }
    if (indices) {
      gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, gl.createBuffer());
      gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, indices, gl.STATIC_DRAW);
    }
    gl.bindVertexArray(null);
    return vao;
  };

  const mesh = program(MESH), solid = program(SOLID), nodes = program(NODES);
  const meshShape = shape(mesh, { position: model.position, corner: model.corner, rim: model.rim });
  const outlineShape = shape(solid, { position: model.vertices, normal: model.normal }, model.triangles);
  const arteryShape = shape(solid, { position: model.arteries }, model.arteryTriangles);
  const nodeShape = shape(nodes, { position: model.vertices }, model.nodes);

  // Colours come from the stylesheet, so the heart follows the page.
  const css = getComputedStyle(document.documentElement);
  const colour = (name) => {
    const hex = css.getPropertyValue(name).trim();
    return [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255);
  };
  const page = colour("--page"), line = colour("--text"), ink = colour("--ink");

  gl.enable(gl.DEPTH_TEST);
  gl.frontFace(gl.CW); // the model's y axis points down the page
  gl.enable(gl.BLEND);
  gl.blendFuncSeparate(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA, gl.ONE, gl.ONE_MINUS_SRC_ALPHA);

  return (angle) => {
    const width = canvas.clientWidth, height = canvas.clientHeight;
    if (!width || !height) return;
    const ratio = Math.min(window.devicePixelRatio || 1, 2);
    const w = Math.round(width * ratio), h = Math.round(height * ratio);
    if (canvas.width !== w || canvas.height !== h) {
      canvas.width = w;
      canvas.height = h;
    }
    const zoom = Math.min(width / VIEW.width, height / VIEW.height); // CSS pixels per model unit
    const weight = Math.min(1.1, Math.max(0.5, zoom * 1.5)); // finer lines on small screens
    const use = ({ p, at }) => {
      gl.useProgram(p);
      gl.uniform2f(at("fit"), (2 * zoom) / width, (2 * zoom) / height);
      gl.uniform2f(at("pixel"), 2 / width, 2 / height);
      gl.uniform1f(at("angle"), angle);
      gl.uniform3fv(at("ink"), ink);
    };

    gl.viewport(0, 0, w, h);
    gl.clearColor(0, 0, 0, 0);
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);

    use(mesh);
    gl.uniform3fv(mesh.at("page"), page);
    gl.uniform3fv(mesh.at("line"), line);
    gl.uniform1f(mesh.at("ratio"), ratio);
    gl.uniform1f(mesh.at("weight"), weight);
    gl.enable(gl.CULL_FACE);
    gl.cullFace(gl.BACK);
    gl.bindVertexArray(meshShape);
    gl.drawArrays(gl.TRIANGLES, 0, model.position.length / 3);

    use(solid);
    gl.uniform1f(solid.at("grow"), weight * 1.8);
    gl.cullFace(gl.FRONT);
    gl.bindVertexArray(outlineShape);
    gl.drawElements(gl.TRIANGLES, model.triangles.length, gl.UNSIGNED_SHORT, 0);
    gl.disable(gl.CULL_FACE);
    gl.uniform1f(solid.at("grow"), 0);
    gl.bindVertexArray(arteryShape);
    gl.drawElements(gl.TRIANGLES, model.arteryTriangles.length, gl.UNSIGNED_SHORT, 0);

    use(nodes);
    gl.uniform1f(nodes.at("size"), weight * 3.8 * ratio);
    gl.bindVertexArray(nodeShape);
    gl.drawElements(gl.POINTS, model.nodes.length, gl.UNSIGNED_SHORT, 0);
  };
}

async function start(box) {
  const response = await fetch("/models/heart.json");
  if (!response.ok) return;
  const canvas = document.createElement("canvas");
  canvas.setAttribute("aria-hidden", "true"); // the picture's description still applies
  box.append(canvas);
  const draw = createRenderer(canvas, buildModel(await response.json()));
  if (!draw) return canvas.remove();

  // The whole heart is the pause button.
  const button = document.createElement("button");
  button.type = "button";
  button.className = "heart-toggle";
  box.append(button);

  let playing = !matchMedia("(prefers-reduced-motion: reduce)").matches;
  let visible = true, angle = 0, last = 0, frame = 0;
  const step = (now) => {
    angle = (angle + (Math.min(now - last, 100) / 1000 / SECONDS_PER_TURN) * 2 * Math.PI) % (2 * Math.PI);
    last = now;
    draw(angle);
    frame = requestAnimationFrame(step);
  };
  const update = () => {
    cancelAnimationFrame(frame);
    button.setAttribute("aria-label", playing ? "Pause the rotating heart" : "Rotate the heart");
    button.classList.toggle("is-paused", !playing);
    if (playing && visible) {
      last = performance.now();
      frame = requestAnimationFrame(step);
    }
  };

  button.addEventListener("click", () => {
    playing = !playing;
    update();
  });
  new IntersectionObserver(([entry]) => {
    visible = entry.isIntersecting; // no work while scrolled out of view, or behind the banner
    update();
  }, { rootMargin: `-${document.querySelector(".banner").offsetHeight}px 0px 0px` }).observe(box);
  new ResizeObserver(() => draw(angle)).observe(canvas);
  canvas.addEventListener("webglcontextlost", () => {
    cancelAnimationFrame(frame);
    canvas.remove();
    button.remove();
    box.classList.remove("is-live");
    visible = playing = false;
  });

  draw(angle);
  box.classList.add("is-live");
  update();
}

const box = document.querySelector(".heart");
if (box) start(box).catch(() => box.querySelector("canvas")?.remove());
