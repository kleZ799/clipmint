// Animated Bayer-dithered light for the home page, in ClipMint's reds.
//
// A plain-JS port of the Dither component from Magic UI
// (https://magicui.design/docs/components/dither), so the site needs no React.
// The shaders and the "horizon" picture are theirs:
//
//   MIT License. Copyright (c) Magic UI
//   Permission is hereby granted, free of charge, to any person obtaining a
//   copy of this software and associated documentation files (the "Software"),
//   to deal in the Software without restriction, including without limitation
//   the rights to use, copy, modify, merge, publish, distribute, sublicense,
//   and/or sell copies of the Software, and to permit persons to whom the
//   Software is furnished to do so, subject to the following conditions: The
//   above copyright notice and this permission notice shall be included in all
//   copies or substantial portions of the Software. THE SOFTWARE IS PROVIDED
//   "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT
//   NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR
//   PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT
//   HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN
//   ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN
//   CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.
//
// Use: <div class="dither" aria-hidden="true"></div> fills its positioned parent.
// It is decoration: with no script or no WebGL2 the CSS glow behind it stays.
(() => {
  const STOPS = ["#4d0010", "#c80029", "#ff0033", "#ff4d6d"]; // dimmest dots to brightest
  const INTENSITY = 0.68;
  const DOT = 1.5; // CSS pixels
  const FPS = 30;
  const FIELD_SCALE = 0.6; // the light renders small, then blooms

  // A low sun on the bottom edge, with haze bands that drift up through it.
  const HORIZON = `
float field(vec2 uv, float t) {
  vec2 p = uv * uSize;
  vec2 size = uSize;
  float r = max(min(size.x * 0.42, size.y * 0.8), 90.0);
  vec2 d = (p - vec2(0.5 * size.x, -0.15 * r)) / vec2(1.25 * r, r);
  float wobble = fbm(vec2(atan(d.y, d.x) * 1.8, t * 0.04)) - 0.5;
  float rim = length(d) * (1.0 + 0.14 * wobble);
  float sun = exp(-3.4 * max(rim - 0.42, 0.0)) * 0.78;
  float h = p.y / r;
  float drift = (fbm(vec2(p.x / 320.0, t * 0.03)) - 0.5) * 2.4;
  float band = 0.5 + 0.5 * sin(log(1.0 + 7.0 * h) * 8.0 - t * 0.45 + drift);
  float haze = smoothstep(0.25, 0.95, band) * exp(-1.9 * h) * 0.5;
  float ground = exp(-p.y / 22.0) * 0.32;
  float sides = smoothstep(0.0, 0.2, uv.x) * smoothstep(1.0, 0.8, uv.x);
  return (sun * (1.0 + haze) + haze * 0.35 + ground) * sides * (1.0 + 0.04 * sin(t * 0.4));
}`;

  const VERTEX = `#version 300 es
void main() {
  vec2 corner = vec2(gl_VertexID == 1 ? 3.0 : -1.0, gl_VertexID == 2 ? 3.0 : -1.0);
  gl_Position = vec4(corner, 0.0, 1.0);
}`;

  const LIGHT = `#version 300 es
precision highp float;
uniform vec2 uView;
uniform vec2 uSize;
uniform float uTime;
out vec4 outColor;
float hash(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
float noise(vec2 p) {
  vec2 i = floor(p);
  vec2 f = fract(p);
  f = f * f * (3.0 - 2.0 * f);
  return mix(mix(hash(i), hash(i + vec2(1.0, 0.0)), f.x),
             mix(hash(i + vec2(0.0, 1.0)), hash(i + vec2(1.0, 1.0)), f.x), f.y);
}
float fbm(vec2 p) {
  float sum = 0.0;
  float amp = 0.5;
  mat2 turn = mat2(0.8, 0.6, -0.6, 0.8);
  for (int i = 0; i < 5; i++) {
    sum += amp * noise(p);
    p = turn * p * 2.0 + 11.7;
    amp *= 0.5;
  }
  return sum;
}
${HORIZON}
void main() {
  outColor = vec4(clamp(field(gl_FragCoord.xy / uView, uTime), 0.0, 1.0), 0.0, 0.0, 1.0);
}`;

  // Reads the light with a bloom, then thresholds it against an 8x8 Bayer
  // matrix: one canvas pixel per dot.
  const DOTS = `#version 300 es
precision highp float;
uniform sampler2D uField;
uniform vec2 uView;
uniform vec2 uSize;
uniform vec4 uStops[${STOPS.length}];
uniform float uIntensity;
uniform vec2 uPointer;
uniform float uPointerOn;
out vec4 outColor;
float bayer(vec2 cell) {
  vec2 c = floor(cell);
  float sum = 0.0;
  float weight = 16.0;
  for (int i = 0; i < 3; i++) {
    vec2 b = mod(c, 2.0);
    sum += weight * mod(2.0 * b.x + 3.0 * b.y, 4.0);
    c = floor(c * 0.5);
    weight *= 0.25;
  }
  return (sum + 0.5) / 64.0;
}
void main() {
  vec2 uv = gl_FragCoord.xy / uView;
  float base = texture(uField, uv).r;
  float halo = textureLod(uField, uv, 1.0).r * 0.45
    + textureLod(uField, uv, 2.2).r * 0.35
    + textureLod(uField, uv, 3.4).r * 0.2;
  float v = base + 0.55 * halo;
  float over = max(v - 0.85, 0.0);
  v = min(v, 0.85) + over / (1.0 + 4.0 * over);
  v = clamp(v * uIntensity, 0.0, 1.0);
  vec2 away = (uv - uPointer) * uSize;
  v = min(v + uPointerOn * exp(-dot(away, away) / 28000.0) * (0.35 + 0.5 * v), 1.0);
  v = max(v - 0.02, 0.0) / 0.98; // empty areas stay empty
  float on = step(bayer(gl_FragCoord.xy), v);
  float at = v * float(${STOPS.length - 1});
  int i = int(min(floor(at), float(${STOPS.length - 2})));
  outColor = mix(uStops[i], uStops[i + 1], at - float(i)) * on;
}`;

  const reduced = matchMedia("(prefers-reduced-motion: reduce)");
  const ease = (from, to, rate, dt) => from + (to - from) * (1 - Math.exp(-rate * dt));
  const stops = new Float32Array(STOPS.flatMap((hex) => [
    ...[1, 3, 5].map((k) => parseInt(hex.slice(k, k + 2), 16) / 255), 1,
  ]));

  // Compiles both shaders and returns what draws one frame, or null.
  function createRenderer(canvas) {
    const gl = canvas.getContext("webgl2", {
      alpha: true, premultipliedAlpha: true, antialias: false, depth: false, stencil: false, powerPreference: "low-power",
    });
    if (!gl) return null;
    const program = (fragment, names) => {
      const p = gl.createProgram();
      for (const [type, source] of [[gl.VERTEX_SHADER, VERTEX], [gl.FRAGMENT_SHADER, fragment]]) {
        const s = gl.createShader(type);
        gl.shaderSource(s, source);
        gl.compileShader(s);
        gl.attachShader(p, s);
      }
      gl.linkProgram(p);
      if (!gl.getProgramParameter(p, gl.LINK_STATUS)) return null;
      return { p, at: Object.fromEntries(names.map((n) => [n, gl.getUniformLocation(p, n)])) };
    };
    const a = program(LIGHT, ["uView", "uSize", "uTime"]);
    const b = program(DOTS, ["uField", "uView", "uSize", "uStops", "uIntensity", "uPointer", "uPointerOn"]);
    if (!a || !b) return null;

    const texture = gl.createTexture();
    gl.bindTexture(gl.TEXTURE_2D, texture);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    const buffer = gl.createFramebuffer();
    let small = [1, 1];

    return {
      maxDots: Math.min(4096, gl.getParameter(gl.MAX_TEXTURE_SIZE)),
      resize(w, h) {
        small = [w, h].map((v) => Math.max(1, Math.round(v * FIELD_SCALE)));
        gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, small[0], small[1], 0, gl.RGBA, gl.UNSIGNED_BYTE, null);
        gl.bindFramebuffer(gl.FRAMEBUFFER, buffer);
        gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, texture, 0);
      },
      draw(w, h, time, pointer) {
        gl.bindFramebuffer(gl.FRAMEBUFFER, buffer);
        gl.viewport(0, 0, small[0], small[1]);
        gl.useProgram(a.p);
        gl.uniform2f(a.at.uView, small[0], small[1]);
        gl.uniform2f(a.at.uSize, w, h);
        gl.uniform1f(a.at.uTime, time);
        gl.drawArrays(gl.TRIANGLES, 0, 3);
        gl.bindFramebuffer(gl.FRAMEBUFFER, null);
        gl.generateMipmap(gl.TEXTURE_2D);

        gl.viewport(0, 0, canvas.width, canvas.height);
        gl.useProgram(b.p);
        gl.uniform1i(b.at.uField, 0);
        gl.uniform2f(b.at.uView, canvas.width, canvas.height);
        gl.uniform2f(b.at.uSize, w, h);
        gl.uniform4fv(b.at.uStops, stops);
        gl.uniform1f(b.at.uIntensity, INTENSITY);
        gl.uniform2f(b.at.uPointer, pointer.x / w, pointer.y / h);
        gl.uniform1f(b.at.uPointerOn, pointer.glow);
        gl.drawArrays(gl.TRIANGLES, 0, 3);
      },
    };
  }

  function mount(root) {
    const pointer = { x: 0, y: 0, glow: 0, clientX: 0, clientY: 0, on: false };
    const canvas = document.createElement("canvas");
    let renderer = null, near = false, raf = 0, last = 0, clock = 10, w = 0, h = 0;

    const draw = () => { if (renderer && w) renderer.draw(w, h, clock, pointer); };

    // A dot is a whole number of device pixels, so dots stay crisp squares on
    // any screen. The canvas may overhang by under a dot; the root clips it.
    const resize = () => {
      if (!renderer || !root.clientWidth || !root.clientHeight) return;
      const dpr = devicePixelRatio || 1;
      let size = Math.max(1, Math.round(DOT * dpr));
      while (Math.max(root.clientWidth, root.clientHeight) * dpr / size > renderer.maxDots) size++;
      canvas.width = Math.ceil(root.clientWidth * dpr / size);
      canvas.height = Math.ceil(root.clientHeight * dpr / size);
      w = canvas.width * size / dpr;
      h = canvas.height * size / dpr;
      canvas.style.width = w + "px";
      canvas.style.height = h + "px";
      renderer.resize(w, h);
      draw();
    };

    const tick = (now) => {
      raf = requestAnimationFrame(tick);
      if (last && now - last < 1000 / FPS - 2) return;
      const dt = last ? Math.min((now - last) / 1000, 2) : 0;
      last = now;
      clock += dt;
      // The dots brighten under the pointer, and the glow trails it a little.
      let inside = false;
      if (pointer.on) {
        const r = root.getBoundingClientRect();
        const x = pointer.clientX - r.left, y = r.top + h - pointer.clientY;
        inside = x >= 0 && x <= r.width && pointer.clientY >= r.top && pointer.clientY <= r.bottom;
        const trail = pointer.glow > 0.002;
        pointer.x = trail ? ease(pointer.x, x, 6, dt) : x;
        pointer.y = trail ? ease(pointer.y, y, 6, dt) : y;
      }
      pointer.glow = ease(pointer.glow, inside ? 1 : 0, 4, dt);
      draw();
    };

    // Moves only while it is near the screen, the tab is open and motion is
    // allowed. Otherwise it holds the last frame.
    const sync = () => {
      const run = renderer && near && !document.hidden && !reduced.matches;
      if (run && !raf) { last = 0; raf = requestAnimationFrame(tick); }
      else if (!run && raf) { cancelAnimationFrame(raf); raf = 0; }
    };

    const start = () => {
      renderer = createRenderer(canvas);
      if (!renderer) return;
      root.appendChild(canvas);
      resize();
      root.classList.add("ready");
      sync();
    };
    canvas.addEventListener("webglcontextlost", (e) => {
      e.preventDefault();
      renderer = null;
      root.classList.remove("ready");
      sync();
    });
    canvas.addEventListener("webglcontextrestored", start);

    let started = false;
    new IntersectionObserver((entries) => {
      near = entries[entries.length - 1].isIntersecting;
      if (near && !started) { started = true; start(); } else sync();
    }, { rootMargin: "100px" }).observe(root);
    new ResizeObserver(resize).observe(root);
    // Zooming, or another screen, changes the pixel ratio without a resize.
    addEventListener("resize", resize);
    document.addEventListener("visibilitychange", sync);
    reduced.addEventListener("change", sync);

    // Mouse and pen only: on a phone a finger there is scrolling.
    addEventListener("pointermove", (e) => {
      if (e.pointerType === "touch") return;
      pointer.clientX = e.clientX;
      pointer.clientY = e.clientY;
      pointer.on = true;
    }, { passive: true });
    document.documentElement.addEventListener("pointerleave", () => (pointer.on = false));
  }

  document.querySelectorAll(".dither").forEach(mount);
})();
