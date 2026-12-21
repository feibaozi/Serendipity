"use client";

import {
  forwardRef,
  useEffect,
  useImperativeHandle,
  useRef,
  useSyncExternalStore,
  type CSSProperties,
  type ReactNode,
} from "react";
import * as THREE from "three";
import { cn } from "@/components/ui/cn";

export type RibbonTypePath = "wave" | "loop" | "helix";

export type RibbonTypeDirection = "left" | "right";

export interface RibbonTypeProps {
  text?: string;
  separator?: string;
  colors?: [string, string];
  band?: boolean;
  path?: RibbonTypePath;
  ribbons?: number;
  gap?: number;
  ribbonWidth?: number;
  textScale?: number;
  fontFamily?: string;
  fontWeight?: number;
  letterSpacing?: number;
  amplitude?: number;
  frequency?: number;
  depth?: number;
  twist?: number;
  twistSpeed?: number;
  speed?: number;
  direction?: RibbonTypeDirection;
  flow?: number;
  tilt?: number;
  perspective?: number;
  shading?: number;
  sheen?: number;
  hoverSpeed?: number;
  draggable?: boolean;
  clickTwist?: boolean;
  autoTwist?: number;
  intro?: boolean;
  paused?: boolean;
  quality?: number;
  className?: string;
  style?: CSSProperties;
  children?: ReactNode;
}

export interface RibbonTypeHandle {
  twist: (position?: number) => void;
  replay: () => void;
}

type Settings = Required<Omit<RibbonTypeProps, "className" | "style" | "children">> & { reduced: boolean };

interface Controller {
  sync: () => void;
  twist: (position?: number) => void;
  replay: () => void;
  destroy: () => void;
}

interface Wave {
  lane: number;
  origin: number;
  start: number;
}

interface Lane {
  points: Float32Array;
  lengths: Float32Array;
  total: number;
}

const TAU = Math.PI * 2;
const WAVE_SPEED = 760;
const WAVE_WIDTH = 460;

const vertexShader = `
attribute float aLane;
varying vec2 vUv;
varying vec3 vNormal;
varying vec3 vWorld;
varying float vLane;
void main() {
  vUv = uv;
  vLane = aLane;
  vec4 world = modelMatrix * vec4(position, 1.0);
  vWorld = world.xyz;
  vNormal = normalize(mat3(modelMatrix) * normal);
  gl_Position = projectionMatrix * viewMatrix * world;
}
`;

const fragmentShader = `
uniform sampler2D uText;
uniform vec3 uBand;
uniform vec3 uInk;
uniform float uBandOn;
uniform float uShading;
uniform float uSheen;
uniform float uOpacity;
uniform vec3 uLight;
varying vec2 vUv;
varying vec3 vNormal;
varying vec3 vWorld;
varying float vLane;
void main() {
  vec3 n = normalize(vNormal);
  bool front = gl_FrontFacing;
  if (!front) n = -n;
  vec3 view = normalize(cameraPosition - vWorld);
  float facing = dot(n, uLight);
  float wrap = facing * 0.5 + 0.5;
  float light = mix(1.0, 0.3 + 0.62 * wrap * wrap + 0.2 * max(facing, 0.0), uShading);
  vec3 halfway = normalize(uLight + view);
  float spec = pow(max(dot(n, halfway), 0.0), 56.0) * uSheen * 0.55;
  float rim = pow(1.0 - abs(dot(n, view)), 4.0) * uSheen * 0.22;
  float glyph = texture2D(uText, vUv).a;
  bool swapped = mod(vLane, 2.0) > 0.5;
  vec3 band = swapped ? uInk : uBand;
  vec3 ink = swapped ? uBand : uInk;
  vec3 color;
  float alpha = 1.0;
  if (uBandOn > 0.5) {
    vec3 surface = front ? mix(band, ink, glyph) : band * 0.6;
    color = surface * light + vec3(spec + rim);
  } else {
    color = ink * light * (front ? 1.0 : 0.55) + vec3(spec * glyph);
    alpha = glyph;
    if (alpha < 0.01) discard;
  }
  gl_FragColor = vec4(color, alpha * uOpacity);
  #include <colorspace_fragment>
}
`;

const clamp = (value: number, min: number, max: number) => Math.min(max, Math.max(min, value));

const finite = (value: number, fallback: number) => (Number.isFinite(value) ? value : fallback);

const smoothstep = (x: number) => {
  const t = clamp(x, 0, 1);
  return t * t * (3 - 2 * t);
};

let probe: CanvasRenderingContext2D | null = null;

const readColor = (value: string, fallback: string) => {
  if (typeof document === "undefined" || !value) return fallback;
  if (typeof CSS !== "undefined" && typeof CSS.supports === "function" && !CSS.supports("color", value)) return fallback;
  if (!probe) {
    const surface = document.createElement("canvas");
    surface.width = 1;
    surface.height = 1;
    probe = surface.getContext("2d", { willReadFrequently: true });
  }
  if (!probe) return fallback;
  probe.clearRect(0, 0, 1, 1);
  probe.fillStyle = "#000";
  probe.fillStyle = value;
  probe.fillRect(0, 0, 1, 1);
  const data = probe.getImageData(0, 0, 1, 1).data;
  return `rgb(${data[0]}, ${data[1]}, ${data[2]})`;
};

const subscribeToMotion = (notify: () => void) => {
  const media = window.matchMedia("(prefers-reduced-motion: reduce)");
  media.addEventListener("change", notify);
  return () => media.removeEventListener("change", notify);
};

const readMotion = () =>
  typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

const splitGraphemes = (value: string) => {
  if (typeof Intl !== "undefined" && "Segmenter" in Intl) {
    const segmenter = new Intl.Segmenter(undefined, { granularity: "grapheme" });
    return Array.from(segmenter.segment(value), (part) => part.segment);
  }
  return Array.from(value);
};

const createRibbon = (root: HTMLElement, settingsRef: { current: Settings }): Controller | null => {
  const doc = root.ownerDocument;
  const view = doc.defaultView ?? window;
  const canvas = doc.createElement("canvas");
  canvas.setAttribute("aria-hidden", "true");
  canvas.style.cssText = "position:absolute;inset:0;width:100%;height:100%;display:block;touch-action:pan-y";
  root.insertBefore(canvas, root.firstChild);
  let renderer: THREE.WebGLRenderer;
  try {
    renderer = new THREE.WebGLRenderer({ canvas, alpha: true, antialias: true, premultipliedAlpha: true });
  } catch {
    canvas.remove();
    return null;
  }
  renderer.setClearColor(0x000000, 0);
  const S = () => settingsRef.current;
  const now = () => performance.now() / 1000;

  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(32, 1, 1, 20000);
  const geometry = new THREE.BufferGeometry();
  const textCanvas = doc.createElement("canvas");
  const texture = new THREE.CanvasTexture(textCanvas);
  texture.wrapS = THREE.RepeatWrapping;
  texture.wrapT = THREE.ClampToEdgeWrapping;
  texture.minFilter = THREE.LinearMipmapLinearFilter;
  texture.magFilter = THREE.LinearFilter;
  texture.generateMipmaps = true;
  texture.anisotropy = renderer.capabilities.getMaxAnisotropy();
  const bandColor = new THREE.Color("#5227FF");
  const inkColor = new THREE.Color("#FFFFFF");
  const material = new THREE.ShaderMaterial({
    vertexShader,
    fragmentShader,
    uniforms: {
      uText: { value: texture },
      uBand: { value: bandColor },
      uInk: { value: inkColor },
      uBandOn: { value: 1 },
      uShading: { value: 0.6 },
      uSheen: { value: 0.4 },
      uOpacity: { value: 0 },
      uLight: { value: new THREE.Vector3(-0.35, 0.55, 0.76).normalize() },
    },
    side: THREE.DoubleSide,
    transparent: true,
  });
  const mesh = new THREE.Mesh(geometry, material);
  mesh.frustumCulled = false;
  scene.add(mesh);

  let raf = 0;
  let last = 0;
  let destroyed = false;
  let visible = true;
  let started = false;
  let width = 1;
  let height = 1;
  let segments = 0;
  let laneCount = 0;
  let textKey = "";
  let colourKey = "";
  let phrase = 1;
  let clock = 0;
  let scroll = 0;
  let pace = 1;
  let fling = 0;
  let born = 0;
  let nextAuto = 0;
  let positions = new Float32Array(0);
  let normals = new Float32Array(0);
  let uvs = new Float32Array(0);
  const lanes: Lane[] = [];
  const waves: Wave[] = [];
  const pointer = { inside: false, down: false, id: -1, x: 0, y: 0, startX: 0, startY: 0, startAt: 0, lastX: 0, lastAt: 0, moved: false };
  const projected = new THREE.Vector3();

  const allocate = () => {
    const s = S();
    const nextSegments = Math.round(clamp(finite(s.quality, 1), 0.4, 1) * 520);
    const nextLanes = Math.round(clamp(finite(s.ribbons, 1), 1, 3));
    if (nextSegments === segments && nextLanes === laneCount) return;
    segments = nextSegments;
    laneCount = nextLanes;
    const verts = (segments + 1) * 2 * laneCount;
    positions = new Float32Array(verts * 3);
    normals = new Float32Array(verts * 3);
    uvs = new Float32Array(verts * 2);
    const laneIds = new Float32Array(verts);
    const index: number[] = [];
    for (let lane = 0; lane < laneCount; lane++) {
      const base = lane * (segments + 1) * 2;
      for (let i = 0; i <= segments; i++) {
        laneIds[base + i * 2] = lane;
        laneIds[base + i * 2 + 1] = lane;
      }
      for (let i = 0; i < segments; i++) {
        const a = base + i * 2;
        index.push(a, a + 2, a + 1, a + 1, a + 2, a + 3);
      }
    }
    lanes.length = 0;
    for (let lane = 0; lane < laneCount; lane++) {
      lanes.push({ points: new Float32Array((segments + 1) * 3), lengths: new Float32Array(segments + 1), total: 1 });
    }
    geometry.dispose();
    geometry.setAttribute("position", new THREE.BufferAttribute(positions, 3).setUsage(THREE.DynamicDrawUsage));
    geometry.setAttribute("normal", new THREE.BufferAttribute(normals, 3).setUsage(THREE.DynamicDrawUsage));
    geometry.setAttribute("uv", new THREE.BufferAttribute(uvs, 2).setUsage(THREE.DynamicDrawUsage));
    geometry.setAttribute("aLane", new THREE.BufferAttribute(laneIds, 1));
    geometry.setIndex(index);
  };

  const paintText = () => {
    const s = S();
    const family = !s.fontFamily || s.fontFamily === "inherit" ? view.getComputedStyle(root).fontFamily : s.fontFamily;
    const weight = Math.round(clamp(finite(s.fontWeight, 700), 100, 900));
    const spacing = clamp(finite(s.letterSpacing, 0.06), -0.2, 1);
    const scale = clamp(finite(s.textScale, 0.5), 0.15, 0.95);
    const content = `${s.text ?? ""}${s.separator ?? ""}`;
    const key = `${content}|${family}|${weight}|${spacing}|${scale}`;
    if (key === textKey) return;
    textKey = key;
    const context = textCanvas.getContext("2d");
    if (!context) return;
    const glyphs = splitGraphemes(content.length > 0 ? content : " ");
    let fontPx = 120;
    const font = (px: number) => `${weight} ${px}px ${family}`;
    context.font = font(fontPx);
    const advance = (px: number) => {
      context.font = font(px);
      return glyphs.reduce((sum, glyph) => sum + context.measureText(glyph).width + spacing * px, 0);
    };
    let total = advance(fontPx);
    if (total > 8000) {
      fontPx = Math.max(24, Math.floor((fontPx * 8000) / total));
      total = advance(fontPx);
    }
    const textureHeight = Math.round(fontPx / scale);
    textCanvas.width = Math.max(2, Math.ceil(total));
    textCanvas.height = Math.max(2, textureHeight);
    context.clearRect(0, 0, textCanvas.width, textCanvas.height);
    context.font = font(fontPx);
    context.fillStyle = "#fff";
    context.textBaseline = "alphabetic";
    const metrics = context.measureText("H");
    const capHeight = metrics.actualBoundingBoxAscent || fontPx * 0.7;
    const baseline = textureHeight / 2 + capHeight / 2;
    let x = (spacing * fontPx) / 2;
    for (const glyph of glyphs) {
      context.fillText(glyph, x, baseline);
      x += context.measureText(glyph).width + spacing * fontPx;
    }
    phrase = textCanvas.width / textCanvas.height;
    texture.dispose();
    texture.needsUpdate = true;
  };

  const colours = () => {
    const s = S();
    const pair = Array.isArray(s.colors) ? s.colors : [];
    let computed = "";
    const pick = (value: string | undefined, fallback: string) => {
      const trimmed = (value ?? "").trim();
      if (trimmed && trimmed.toLowerCase() !== "currentcolor") return readColor(trimmed, fallback);
      if (!computed) computed = view.getComputedStyle(root).color;
      return readColor(computed, fallback);
    };
    const band = pick(pair[0], "#5227FF");
    const ink = pick(pair[1], "#FFFFFF");
    const key = `${band}|${ink}`;
    if (key === colourKey) return;
    colourKey = key;
    bandColor.setStyle(band);
    inkColor.setStyle(ink);
  };

  const layout = () => {
    const s = S();
    const rect = root.getBoundingClientRect();
    width = Math.max(1, rect.width);
    height = Math.max(1, rect.height);
    const ratio = Math.min(view.devicePixelRatio || 1, 2) * clamp(finite(s.quality, 1), 0.5, 1);
    renderer.setPixelRatio(ratio);
    renderer.setSize(width, height, false);
    const fov = clamp(finite(s.perspective, 32), 10, 80);
    camera.fov = fov;
    camera.aspect = width / height;
    camera.position.set(0, 0, height / 2 / Math.tan((fov * Math.PI) / 360));
    camera.near = 1;
    camera.far = camera.position.z * 6;
    camera.lookAt(0, 0, 0);
    camera.updateProjectionMatrix();
  };

  const curve = (lane: number, t: number, out: Float32Array, offset: number) => {
    const s = S();
    const amplitude = finite(s.amplitude, 70);
    const frequency = clamp(finite(s.frequency, 1.1), 0, 6);
    const depth = finite(s.depth, 120);
    const phase = clock * clamp(finite(s.flow, 0.35), -4, 4) + lane * 1.9;
    const gap = finite(s.gap, 120);
    const shift = (lane - (laneCount - 1) / 2) * gap;
    if (s.path === "loop") {
      const radius = Math.min(width * 0.34, height * 0.95);
      const a = -TAU * t;
      out[offset] = radius * Math.cos(a);
      out[offset + 1] = shift + amplitude * 0.35 * Math.sin(2 * a + phase);
      out[offset + 2] = radius * Math.sin(a) + depth * 0.15 * Math.sin(3 * a - phase);
      return;
    }
    const span = width * 1.3;
    const u = ((t - 0.5) * span) / width;
    if (s.path === "helix") {
      const angle = TAU * frequency * u + phase;
      const radius = Math.abs(amplitude) * 0.9 + 1;
      out[offset] = (t - 0.5) * span;
      out[offset + 1] = shift + radius * Math.cos(angle);
      out[offset + 2] = radius * Math.sin(angle);
      return;
    }
    out[offset] = (t - 0.5) * span;
    out[offset + 1] = shift + amplitude * Math.sin(TAU * frequency * u + phase);
    out[offset + 2] = depth * Math.sin(TAU * frequency * 0.5 * u + phase * 0.6 + 1.3 + lane);
  };

  const twistAt = (lane: number, length: number, total: number, closed: boolean, time: number) => {
    const s = S();
    const travel = clock * clamp(finite(s.twistSpeed, 0.12), -4, 4) * TAU + lane * 1.7;
    const along = closed ? (TAU * 2 * length) / total : Math.PI * (length / Math.max(1, width));
    let angle = TAU * clamp(finite(s.twist, 0.12), 0, 2) * Math.sin(along + travel);
    for (const wave of waves) {
      if (wave.lane !== lane) continue;
      const front = (time - wave.start) * WAVE_SPEED;
      let distance = Math.abs(length - wave.origin);
      if (closed) distance = Math.min(distance, total - distance);
      angle += TAU * smoothstep((front - distance) / WAVE_WIDTH);
    }
    return angle;
  };

  const build = (time: number) => {
    const s = S();
    const half = clamp(finite(s.ribbonWidth, 76), 8, 400) / 2;
    const closed = s.path === "loop";
    for (let lane = 0; lane < laneCount; lane++) {
      const data = lanes[lane];
      const points = data.points;
      for (let i = 0; i <= segments; i++) curve(lane, closed ? i / segments : i / segments, points, i * 3);
      let total = 0;
      data.lengths[0] = 0;
      for (let i = 1; i <= segments; i++) {
        const dx = points[i * 3] - points[i * 3 - 3];
        const dy = points[i * 3 + 1] - points[i * 3 - 2];
        const dz = points[i * 3 + 2] - points[i * 3 - 1];
        total += Math.hypot(dx, dy, dz);
        data.lengths[i] = total;
      }
      data.total = Math.max(1, total);
      const phraseLength = half * 2 * phrase;
      const repeat = closed ? Math.max(1, Math.round(data.total / phraseLength)) : 0;
      const unit = closed ? data.total / repeat : phraseLength;
      const base = lane * (segments + 1) * 2;
      for (let i = 0; i <= segments; i++) {
        const prev = closed ? (i === 0 ? segments - 1 : i - 1) : Math.max(0, i - 1);
        const next = closed ? (i === segments ? 1 : i + 1) : Math.min(segments, i + 1);
        let tx = points[next * 3] - points[prev * 3];
        let ty = points[next * 3 + 1] - points[prev * 3 + 1];
        let tz = points[next * 3 + 2] - points[prev * 3 + 2];
        const tl = Math.hypot(tx, ty, tz) || 1;
        tx /= tl;
        ty /= tl;
        tz /= tl;
        let hx = 0;
        let hy = 0;
        let hz = 1;
        if (s.path === "loop") {
          const a = (-TAU * i) / segments;
          hx = Math.cos(a);
          hy = 0;
          hz = Math.sin(a);
        } else if (s.path === "helix") {
          hx = 0;
          hy = points[i * 3 + 1] - (lane - (laneCount - 1) / 2) * finite(s.gap, 120);
          hz = points[i * 3 + 2];
          const hl = Math.hypot(hy, hz) || 1;
          hy /= hl;
          hz /= hl;
        }
        const dot = hx * tx + hy * ty + hz * tz;
        let fx = hx - dot * tx;
        let fy = hy - dot * ty;
        let fz = hz - dot * tz;
        const fl = Math.hypot(fx, fy, fz) || 1;
        fx /= fl;
        fy /= fl;
        fz /= fl;
        const wx = fy * tz - fz * ty;
        const wy = fz * tx - fx * tz;
        const wz = fx * ty - fy * tx;
        const angle = twistAt(lane, data.lengths[i], data.total, closed, time);
        const c = Math.cos(angle);
        const sn = Math.sin(angle);
        const ax = c * wx + sn * fx;
        const ay = c * wy + sn * fy;
        const az = c * wz + sn * fz;
        const nx = ty * az - tz * ay;
        const ny = tz * ax - tx * az;
        const nz = tx * ay - ty * ax;
        const v = (base + i * 2) * 3;
        const px = points[i * 3];
        const py = points[i * 3 + 1];
        const pz = points[i * 3 + 2];
        positions[v] = px - ax * half;
        positions[v + 1] = py - ay * half;
        positions[v + 2] = pz - az * half;
        positions[v + 3] = px + ax * half;
        positions[v + 4] = py + ay * half;
        positions[v + 5] = pz + az * half;
        normals[v] = nx;
        normals[v + 1] = ny;
        normals[v + 2] = nz;
        normals[v + 3] = nx;
        normals[v + 4] = ny;
        normals[v + 5] = nz;
        const u = (data.lengths[i] - scroll * (lane % 2 === 1 ? -1 : 1)) / unit;
        const t = (base + i * 2) * 2;
        uvs[t] = u;
        uvs[t + 1] = 0;
        uvs[t + 2] = u;
        uvs[t + 3] = 1;
      }
    }
    (geometry.getAttribute("position") as THREE.BufferAttribute).needsUpdate = true;
    (geometry.getAttribute("normal") as THREE.BufferAttribute).needsUpdate = true;
    (geometry.getAttribute("uv") as THREE.BufferAttribute).needsUpdate = true;
  };

  const nearest = (clientX: number, clientY: number) => {
    const rect = root.getBoundingClientRect();
    const x = clientX - rect.left;
    const y = clientY - rect.top;
    let best = Infinity;
    let lane = 0;
    let origin = 0;
    mesh.updateMatrixWorld();
    for (let l = 0; l < laneCount; l++) {
      const data = lanes[l];
      for (let i = 0; i <= segments; i += 3) {
        projected.set(data.points[i * 3], data.points[i * 3 + 1], data.points[i * 3 + 2]).applyMatrix4(mesh.matrixWorld).project(camera);
        const sx = (projected.x * 0.5 + 0.5) * width;
        const sy = (0.5 - projected.y * 0.5) * height;
        const d = Math.hypot(sx - x, sy - y) - (projected.z < 1 ? 0 : 1e6);
        if (d < best) {
          best = d;
          lane = l;
          origin = data.lengths[i];
        }
      }
    }
    return { lane, origin };
  };

  const fireWave = (lane: number, origin: number, time: number) => {
    if (S().reduced) return;
    if (waves.length > 6) waves.shift();
    waves.push({ lane, origin, start: time });
  };

  const schedule = () => {
    if (destroyed || !visible || raf) return;
    raf = view.requestAnimationFrame(frame);
  };

  function frame(stamp: number) {
    raf = 0;
    if (destroyed) return;
    const s = S();
    const dt = last ? clamp((stamp - last) / 1000, 1 / 240, 1 / 20) : 1 / 60;
    last = stamp;
    const time = now();
    const still = s.reduced || s.paused;
    if (!started) {
      started = true;
      born = time;
      nextAuto = time + Math.max(1.5, finite(s.autoTwist, 0));
      if (s.intro && !s.reduced) for (let lane = 0; lane < laneCount; lane++) fireWave(lane, 0, time + lane * 0.12);
    }
    if (!still) clock += dt;
    const hoverTarget = pointer.inside && !pointer.down ? clamp(finite(s.hoverSpeed, 0.3), 0, 1) : 1;
    pace += (hoverTarget - pace) * (1 - Math.exp(-dt * 4));
    const direction = s.direction === "right" ? -1 : 1;
    const base = still ? 0 : clamp(finite(s.speed, 90), -2000, 2000) * direction * pace;
    if (!pointer.down) fling *= Math.exp(-dt / 0.55);
    scroll += (base + fling) * dt;
    const interval = finite(s.autoTwist, 0);
    if (interval > 0 && !still && time >= nextAuto) {
      nextAuto = time + Math.max(0.5, interval);
      const lane = Math.floor(Math.random() * laneCount);
      const data = lanes[lane];
      if (data) fireWave(lane, data.total * (0.2 + 0.6 * Math.random()), time);
    }
    for (let i = waves.length - 1; i >= 0; i--) {
      const data = lanes[waves[i].lane];
      const reach = data ? (S().path === "loop" ? data.total / 2 : Math.max(waves[i].origin, data.total - waves[i].origin)) : 0;
      if ((time - waves[i].start) * WAVE_SPEED - reach > WAVE_WIDTH) waves.splice(i, 1);
    }
    const fadeIn = s.intro && !s.reduced ? smoothstep((time - born) / 0.6) : 1;
    material.uniforms.uOpacity.value = fadeIn;
    material.uniforms.uBandOn.value = s.band ? 1 : 0;
    material.uniforms.uShading.value = clamp(finite(s.shading, 0.6), 0, 1);
    material.uniforms.uSheen.value = clamp(finite(s.sheen, 0.4), 0, 1);
    material.depthWrite = s.band;
    mesh.rotation.x = (clamp(finite(s.tilt, -6), -80, 80) * Math.PI) / 180;
    build(time);
    renderer.render(scene, camera);
    const moving = !still || Math.abs(fling) > 1 || waves.length > 0 || fadeIn < 1;
    if (moving) schedule();
  }

  const onEnter = () => {
    pointer.inside = true;
    schedule();
  };

  const onLeave = () => {
    pointer.inside = false;
    schedule();
  };

  const onDown = (event: PointerEvent) => {
    if (event.button !== 0 || pointer.down || (event.target !== canvas && event.target !== root)) return;
    pointer.down = true;
    pointer.id = event.pointerId;
    pointer.startX = event.clientX;
    pointer.startY = event.clientY;
    pointer.lastX = event.clientX;
    pointer.startAt = now();
    pointer.lastAt = pointer.startAt;
    pointer.moved = false;
    schedule();
  };

  const onMove = (event: PointerEvent) => {
    if (!pointer.down || event.pointerId !== pointer.id) return;
    const s = S();
    const dx = event.clientX - pointer.lastX;
    const time = now();
    if (Math.hypot(event.clientX - pointer.startX, event.clientY - pointer.startY) > 6) pointer.moved = true;
    if (s.draggable && pointer.moved && event.pointerType !== "touch") {
      const direction = s.direction === "right" ? -1 : 1;
      scroll -= dx * direction;
      const elapsed = Math.max(0.008, time - pointer.lastAt);
      fling = fling * 0.6 + (-dx / elapsed) * direction * 0.4;
      root.style.cursor = "grabbing";
    }
    pointer.lastX = event.clientX;
    pointer.lastAt = time;
    schedule();
  };

  const onUp = (event: PointerEvent) => {
    if (!pointer.down || event.pointerId !== pointer.id) return;
    const s = S();
    pointer.down = false;
    root.style.cursor = "";
    if (now() - pointer.lastAt > 0.12) fling = 0;
    if (!pointer.moved && now() - pointer.startAt < 0.4 && s.clickTwist) {
      const hit = nearest(event.clientX, event.clientY);
      fireWave(hit.lane, hit.origin, now());
    }
    schedule();
  };

  root.addEventListener("pointerenter", onEnter);
  root.addEventListener("pointerleave", onLeave);
  root.addEventListener("pointerdown", onDown);
  view.addEventListener("pointermove", onMove, { passive: true });
  view.addEventListener("pointerup", onUp);
  view.addEventListener("pointercancel", onUp);
  const resizer = new ResizeObserver(() => {
    layout();
    schedule();
  });
  resizer.observe(root);
  const observer = new IntersectionObserver(([entry]) => {
    visible = entry.isIntersecting;
    if (visible) {
      last = 0;
      schedule();
    } else if (raf) {
      view.cancelAnimationFrame(raf);
      raf = 0;
    }
  });
  observer.observe(root);

  allocate();
  colours();
  paintText();
  layout();
  if (doc.fonts && doc.fonts.ready) {
    void doc.fonts.ready.then(() => {
      if (destroyed) return;
      textKey = "";
      paintText();
      schedule();
    });
  }

  return {
    sync: () => {
      allocate();
      colours();
      paintText();
      layout();
      schedule();
    },
    twist: (position?: number) => {
      const lane = 0;
      const data = lanes[lane];
      if (!data) return;
      const at = typeof position === "number" && Number.isFinite(position) ? clamp(position, 0, 1) : 0.5;
      fireWave(lane, data.total * at, now());
      schedule();
    },
    replay: () => {
      started = false;
      waves.length = 0;
      schedule();
    },
    destroy: () => {
      destroyed = true;
      if (raf) view.cancelAnimationFrame(raf);
      resizer.disconnect();
      observer.disconnect();
      root.removeEventListener("pointerenter", onEnter);
      root.removeEventListener("pointerleave", onLeave);
      root.removeEventListener("pointerdown", onDown);
      view.removeEventListener("pointermove", onMove);
      view.removeEventListener("pointerup", onUp);
      view.removeEventListener("pointercancel", onUp);
      geometry.dispose();
      material.dispose();
      texture.dispose();
      renderer.dispose();
      renderer.forceContextLoss();
      canvas.remove();
    },
  };
};

export const RibbonType = forwardRef<RibbonTypeHandle, RibbonTypeProps>(function RibbonType(
  {
    text = "MAKE SPACE FOR IDEAS",
    separator = "  ·  ",
    colors = ["#5227FF", "#FFFFFF"],
    band = true,
    path = "wave",
    ribbons = 1,
    gap = 120,
    ribbonWidth = 76,
    textScale = 0.5,
    fontFamily = "inherit",
    fontWeight = 700,
    letterSpacing = 0.06,
    amplitude = 70,
    frequency = 1.1,
    depth = 120,
    twist = 0.12,
    twistSpeed = 0.12,
    speed = 90,
    direction = "left",
    flow = 0.35,
    tilt = -6,
    perspective = 32,
    shading = 0.6,
    sheen = 0.4,
    hoverSpeed = 0.3,
    draggable = true,
    clickTwist = true,
    autoTwist = 0,
    intro = true,
    paused = false,
    quality = 1,
    className,
    style,
    children,
  },
  ref,
) {
  const rootRef = useRef<HTMLDivElement>(null);
  const controllerRef = useRef<Controller | null>(null);
  const reduced = useSyncExternalStore(subscribeToMotion, readMotion, () => false);

  const settings: Settings = {
    text,
    separator,
    colors,
    band,
    path,
    ribbons,
    gap,
    ribbonWidth,
    textScale,
    fontFamily,
    fontWeight,
    letterSpacing,
    amplitude,
    frequency,
    depth,
    twist,
    twistSpeed,
    speed,
    direction,
    flow,
    tilt,
    perspective,
    shading,
    sheen,
    hoverSpeed,
    draggable,
    clickTwist,
    autoTwist,
    intro,
    paused,
    quality,
    reduced,
  };
  const settingsRef = useRef(settings);

  useEffect(() => {
    settingsRef.current = settings;
    controllerRef.current?.sync();
  });

  useEffect(() => {
    const root = rootRef.current;
    if (!root) return;
    const controller = createRibbon(root, settingsRef);
    controllerRef.current = controller;
    return () => {
      controller?.destroy();
      controllerRef.current = null;
    };
  }, []);

  useImperativeHandle(
    ref,
    () => ({
      twist: (position?: number) => controllerRef.current?.twist(position),
      replay: () => controllerRef.current?.replay(),
    }),
    [],
  );

  return (
    <div
      ref={rootRef}
      role={text ? "img" : undefined}
      aria-label={text || undefined}
      className={cn("relative isolate h-full min-h-[240px] w-full overflow-hidden", className)}
      style={style}
    >
      {children && <div className="relative z-10 h-full w-full">{children}</div>}
    </div>
  );
});

RibbonType.displayName = "RibbonType";

export default RibbonType;
