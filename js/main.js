(function () {
  var canvas = document.querySelector('.dna');
  if (!canvas || !canvas.getContext) return;
  var ctx = canvas.getContext('2d');

  var TURN_SECONDS = 16;       // one full rotation about the axis
  var GROOVE = Math.PI * 0.8;  // offset between strands (major/minor groove)
  var RUNGS_PER_TURN = 10;     // base pairs per helical turn
  var STEP = 3;                // strand segment length in CSS px
  var FADE = 0.1;              // fade over the left and right 10%

  var styles = getComputedStyle(document.documentElement);
  var front = hexToRgb(styles.getPropertyValue('--dna-front'), [234, 242, 255]);
  var back = hexToRgb(styles.getPropertyValue('--dna-back'), [59, 130, 246]);

  var reduceMotion = window.matchMedia &&
    window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  var w = 0, h = 0;

  function hexToRgb(hex, fallback) {
    var m = /^#?([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})$/i.exec((hex || '').trim());
    return m ? [parseInt(m[1], 16), parseInt(m[2], 16), parseInt(m[3], 16)] : fallback;
  }

  // Colour for depth z in [-1, 1] (-1 = far side, 1 = facing the viewer).
  function colour(z, alpha) {
    var t = (z + 1) / 2;
    return 'rgba(' +
      Math.round(back[0] + (front[0] - back[0]) * t) + ',' +
      Math.round(back[1] + (front[1] - back[1]) * t) + ',' +
      Math.round(back[2] + (front[2] - back[2]) * t) + ',' +
      alpha.toFixed(3) + ')';
  }

  // Soft fade at the left and right ends of the helix.
  function edgeFade(x) {
    var f = Math.min(x, w - x) / (w * FADE);
    if (f >= 1) return 1;
    if (f <= 0) return 0;
    return f * f * (3 - 2 * f);
  }

  function resize() {
    var dpr = window.devicePixelRatio || 1;
    w = canvas.clientWidth;
    h = canvas.clientHeight;
    canvas.width = Math.round(w * dpr);
    canvas.height = Math.round(h * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  }

  function draw(phase) {
    ctx.clearRect(0, 0, w, h);
    if (w === 0 || h === 0) return;

    // Axis runs left to right through the vertical centre.
    var cy = h / 2;
    var R = h * 0.42;
    var pitch = h * 2.4;
    var k = 2 * Math.PI / pitch;
    var items = [];

    // Strand segments.
    for (var s = 0; s < 2; s++) {
      var off = s ? GROOVE : 0;
      for (var x = 0; x < w; x += STEP) {
        var x2 = Math.min(x + STEP, w);
        var a1 = k * x + phase + off;
        var a2 = k * x2 + phase + off;
        items.push({
          type: 0,
          z: Math.cos((a1 + a2) / 2),
          x1: x, y1: cy + R * Math.sin(a1),
          x2: x2, y2: cy + R * Math.sin(a2)
        });
      }
    }

    // Base-pair rungs at fixed positions; rotation only changes their angle.
    var spacing = pitch / RUNGS_PER_TURN;
    for (var rx = spacing / 2; rx < w; rx += spacing) {
      var a = k * rx + phase;
      var za = Math.cos(a), zb = Math.cos(a + GROOVE);
      items.push({
        type: 1,
        z: (za + zb) / 2,
        za: za, zb: zb,
        ya: cy + R * Math.sin(a),
        yb: cy + R * Math.sin(a + GROOVE),
        x: rx
      });
    }

    // Painter's algorithm: far things first.
    items.sort(function (p, q) { return p.z - q.z; });

    ctx.lineCap = 'round';
    for (var i = 0; i < items.length; i++) {
      var it = items[i];
      if (it.type === 0) {
        var fade = edgeFade((it.x1 + it.x2) / 2);
        if (fade <= 0) continue;
        var d = (it.z + 1) / 2;
        ctx.strokeStyle = colour(it.z, (0.35 + 0.65 * d) * fade);
        ctx.lineWidth = 1 + 1.6 * d;
        ctx.beginPath();
        ctx.moveTo(it.x1, it.y1);
        ctx.lineTo(it.x2, it.y2);
        ctx.stroke();
      } else {
        var rf = edgeFade(it.x);
        if (rf <= 0) continue;
        var g = ctx.createLinearGradient(0, it.ya, 0, it.yb);
        g.addColorStop(0, colour(it.za, (0.3 + 0.4 * (it.za + 1) / 2) * rf));
        g.addColorStop(1, colour(it.zb, (0.3 + 0.4 * (it.zb + 1) / 2) * rf));
        ctx.strokeStyle = g;
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.moveTo(it.x, it.ya);
        ctx.lineTo(it.x, it.yb);
        ctx.stroke();

        // Nucleotide dots at each end of the rung.
        dot(it.x, it.ya, it.za, rf);
        dot(it.x, it.yb, it.zb, rf);
      }
    }
  }

  function dot(x, y, z, fade) {
    var d = (z + 1) / 2;
    ctx.fillStyle = colour(z, (0.4 + 0.6 * d) * fade);
    ctx.beginPath();
    ctx.arc(x, y, 1.2 + 1.6 * d, 0, 2 * Math.PI);
    ctx.fill();
  }

  var start = null;
  function frame(t) {
    if (start === null) start = t;
    draw(((t - start) / 1000) * (2 * Math.PI / TURN_SECONDS));
    requestAnimationFrame(frame);
  }

  function redrawStatic() { draw(0); }

  resize();
  if (reduceMotion) {
    redrawStatic();
  } else {
    requestAnimationFrame(frame);
  }

  // Flex sizing can change the canvas without a window resize.
  var onResize = function () {
    resize();
    if (reduceMotion) redrawStatic();
  };
  if (window.ResizeObserver) {
    new ResizeObserver(onResize).observe(canvas);
  } else {
    window.addEventListener('resize', onResize);
  }
})();
