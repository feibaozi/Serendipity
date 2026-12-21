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

export type OrbitalTypeLayout = "bands" | "scatter";

export interface OrbitalTypeHandle {
  pulse: (latitude?: number) => void;
}

export interface OrbitalTypeProps {
  text?: string;
  colors?: [string, string];
  fontFamily?: string;
  fontWeight?: number;
  layout?: OrbitalTypeLayout;
  bands?: number;
  glyphScale?: number;
  spacing?: number;
  tilt?: number;
  spin?: number;
  flow?: number;
  alternate?: boolean;
  size?: number;
  perspective?: number;
  backOpacity?: number;
  interactive?: boolean;
  brush?: number;
  clickPulse?: boolean;
  pulseStrength?: number;
  paused?: boolean;
  quality?: number;
  className?: string;
  style?: CSSProperties;
  children?: ReactNode;
}

interface Settings {
  text: string;
  colors: [string, string];
  fontFamily: string;
  fontWeight: number;
  layout: OrbitalTypeLayout;
  bands: number;
  glyphScale: number;
  spacing: number;
  tilt: number;
  spin: number;
  flow: number;
  alternate: boolean;
  size: number;
  perspective: number;
  backOpacity: number;
  interactive: boolean;
  brush: number;
  clickPulse: boolean;
  pulseStrength: number;
  paused: boolean;
  quality: number;
  reduced: boolean;
}

interface Controller {
  sync: () => void;
  destroy: () => void;
  pulse: (latitude: number) => void;
}

const MAX_BANDS = 48;
const ATLAS_HEIGHT = 112;

const subscribeToMotion = (notify: () => void) => {
  const media = window.matchMedia("(prefers-reduced-motion: reduce)");
  media.addEventListener("change", notify);
  return () => media.removeEventListener("change", notify);
};

const readMotion = () =>
  typeof window !== "undefined" &&
  window.matchMedia("(prefers-reduced-motion: reduce)").matches;

const clamp = (value: number, min: number, max: number) =>
  Math.min(max, Math.max(min, value));

const segment = (value: string) =>
  typeof Intl === "undefined" || typeof Intl.Segmenter === "undefined"
    ? Array.from(value)
    : Array.from(new Intl.Segmenter(undefined, { granularity: "grapheme" }).segment(value), (part) => part.segment);

let colorContext: CanvasRenderingContext2D | null = null;

const parseColor = (value: string, fallback: [number, number, number]): [number, number, number] => {
  if (!colorContext) colorContext = document.createElement("canvas").getContext("2d");
  if (!colorContext) return fallback;
  colorContext.fillStyle = "#010203";
  colorContext.fillStyle = value;
  const read = String(colorContext.fillStyle);
  if (read === "#010203" && value.trim().toLowerCase() !== "#010203") return fallback;
  if (read.startsWith("#")) {
    const hex = read.slice(1);
    return [
      parseInt(hex.slice(0, 2), 16) / 255,
      parseInt(hex.slice(2, 4), 16) / 255,
      parseInt(hex.slice(4, 6), 16) / 255,
    ];
  }
  const parts = read.match(/[\d.]+/g);
  if (!parts || parts.length < 3) return fallback;
  return [Number(parts[0]) / 255, Number(parts[1]) / 255, Number(parts[2]) / 255];
};

const vertexShader = `
precision highp float;
in float aBand;
in float aTheta;
in float aPhi;
in vec4 aRect;
in vec2 aSize;
uniform float uAngles[${MAX_BANDS}];
uniform float uSwell[${MAX_BANDS}];
uniform mat3 uRotation;
uniform float uScale;
uniform float uPerspective;
uniform float uAspect;
out vec2 vUv;
out float vFacing;

void main() {
  vec2 corner = position.xy;
  int band = int(aBand);
  float theta = aTheta + uAngles[band];
  float phi = aPhi;
  float swell = uSwell[band];
  vec3 p = vec3(cos(phi) * sin(theta), sin(phi), cos(phi) * cos(theta));
  vec3 along = vec3(cos(theta), 0.0, -sin(theta));
  vec3 up = vec3(-sin(phi) * sin(theta), cos(phi), -sin(phi) * cos(theta));
  vec3 local = p * (1.0 + 0.05 * swell) + (along * corner.x * aSize.x + up * corner.y * aSize.y) * (1.0 + 0.16 * swell);
  vec3 view = uRotation * local;
  vec3 normal = uRotation * p;
  vFacing = normal.z;
  float depth = 1.0 / (1.0 - view.z * uPerspective);
  vUv = vec2(aRect.x + (corner.x + 0.5) * aRect.z, aRect.y + (0.5 - corner.y) * aRect.w);
  gl_Position = vec4(view.x * uScale * depth / uAspect, view.y * uScale * depth, 0.0, 1.0);
}
`;

const fragmentShader = `
precision highp float;
uniform sampler2D uAtlas;
uniform vec3 uFront;
uniform vec3 uBack;
uniform float uBackOpacity;
uniform float uSide;
in vec2 vUv;
in float vFacing;
out vec4 fragColor;

void main() {
  if ((uSide > 0.5) != (vFacing >= 0.0)) discard;
  float coverage = texture(uAtlas, vUv).r;
  float front = smoothstep(-0.15, 0.55, vFacing);
  vec3 color = mix(uBack, uFront, front);
  float alpha = coverage * mix(uBackOpacity, 1.0, front);
  if (alpha < 0.004) discard;
  fragColor = vec4(color * alpha, alpha);
}
`;

interface Atlas {
  texture: THREE.CanvasTexture;
  rects: Map<string, { u: number; v: number; w: number; h: number; advance: number }>;
}

const buildAtlas = (glyphs: string[], font: (size: number) => string): Atlas => {
  const unique = Array.from(new Set(glyphs.filter((glyph) => glyph.trim())));
  const measure = document.createElement("canvas").getContext("2d");
  const size = ATLAS_HEIGHT * 0.72;
  const widths = unique.map((glyph) => {
    if (!measure) return size * 0.6;
    measure.font = font(size);
    return measure.measureText(glyph).width;
  });
  const pad = 8;
  const maxWidth = 1024;
  let x = 0;
  let y = 0;
  const places: { x: number; y: number; w: number }[] = [];
  widths.forEach((w) => {
    const cell = Math.ceil(w) + pad * 2;
    if (x + cell > maxWidth) {
      x = 0;
      y += ATLAS_HEIGHT;
    }
    places.push({ x, y, w: cell });
    x += cell;
  });
  const height = Math.max(ATLAS_HEIGHT, Math.pow(2, Math.ceil(Math.log2(y + ATLAS_HEIGHT))));
  const canvas = document.createElement("canvas");
  canvas.width = maxWidth;
  canvas.height = height;
  const context = canvas.getContext("2d");
  const rects = new Map<string, { u: number; v: number; w: number; h: number; advance: number }>();
  if (context) {
    context.fillStyle = "#000";
    context.fillRect(0, 0, maxWidth, height);
    context.fillStyle = "#fff";
    context.font = font(size);
    context.textBaseline = "alphabetic";
    context.textAlign = "left";
    unique.forEach((glyph, i) => {
      const place = places[i];
      context.fillText(glyph, place.x + pad, place.y + ATLAS_HEIGHT * 0.74);
      rects.set(glyph, {
        u: place.x / maxWidth,
        v: place.y / height,
        w: place.w / maxWidth,
        h: ATLAS_HEIGHT / height,
        advance: widths[i] / size,
      });
    });
  }
  const texture = new THREE.CanvasTexture(canvas);
  texture.flipY = false;
  texture.minFilter = THREE.LinearMipmapLinearFilter;
  texture.magFilter = THREE.LinearFilter;
  texture.generateMipmaps = true;
  texture.anisotropy = 4;
  texture.colorSpace = THREE.NoColorSpace;
  texture.needsUpdate = true;
  return { texture, rects };
};

const createGlobe = (root: HTMLDivElement, settingsRef: { current: Settings }): Controller | null => {
  const canvas = document.createElement("canvas");
  canvas.setAttribute("aria-hidden", "true");
  canvas.style.position = "absolute";
  canvas.style.inset = "0";
  canvas.style.width = "100%";
  canvas.style.height = "100%";
  canvas.style.display = "block";
  canvas.style.pointerEvents = "none";
  root.prepend(canvas);

  let renderer: THREE.WebGLRenderer;
  try {
    renderer = new THREE.WebGLRenderer({ canvas, alpha: true, premultipliedAlpha: true, antialias: true });
  } catch {
    canvas.remove();
    return null;
  }
  if (!renderer.capabilities.isWebGL2) {
    renderer.dispose();
    canvas.remove();
    return null;
  }
  renderer.setClearColor(0x000000, 0);

  const angles = new Float32Array(MAX_BANDS);
  const velocity = new Float32Array(MAX_BANDS);
  const burst = new Float32Array(MAX_BANDS);
  const swell = new Float32Array(MAX_BANDS);
  const rotation = new THREE.Matrix3();
  const material = new THREE.ShaderMaterial({
    glslVersion: THREE.GLSL3,
    vertexShader,
    fragmentShader,
    transparent: true,
    side: THREE.DoubleSide,
    depthTest: false,
    depthWrite: false,
    premultipliedAlpha: true,
    blending: THREE.CustomBlending,
    blendSrc: THREE.OneFactor,
    blendDst: THREE.OneMinusSrcAlphaFactor,
    uniforms: {
      uAngles: { value: angles },
      uSwell: { value: swell },
      uRotation: { value: rotation },
      uScale: { value: 0.8 },
      uPerspective: { value: 0.3 },
      uAspect: { value: 1 },
      uSide: { value: 0 },
      uAtlas: { value: null },
      uFront: { value: new THREE.Vector3(1, 1, 1) },
      uBack: { value: new THREE.Vector3(0.4, 0.3, 1) },
      uBackOpacity: { value: 0.3 },
    },
  });
  const corners = [-0.5, -0.5, 0, 0.5, -0.5, 0, 0.5, 0.5, 0, -0.5, -0.5, 0, 0.5, 0.5, 0, -0.5, 0.5, 0];
  let geometry = new THREE.InstancedBufferGeometry();
  const mesh = new THREE.Mesh(geometry, material);
  mesh.frustumCulled = false;
  const scene = new THREE.Scene();
  scene.add(mesh);
  const camera = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);

  let atlas: Atlas | null = null;
  let layoutKey = "";
  let bandCount = 1;
  let width = 1;
  let height = 1;
  let pixelRatio = 1;
  let spinAngle = 0.6;
  let raf = 0;
  let last = 0;
  let clock = 0;
  let visible = true;
  let destroyed = false;
  const pointer = { x: 0, y: 0, t: 0, inside: false };
  const kicks: { band: number; at: number; amount: number }[] = [];

  const fontFor = () => {
    const settings = settingsRef.current;
    const computed = getComputedStyle(root);
    const family = settings.fontFamily || computed.fontFamily;
    return (size: number) => `${clamp(settings.fontWeight, 100, 900)} ${size}px ${family}`;
  };

  const build = () => {
    const settings = settingsRef.current;
    const text = settings.text.trim() ? settings.text : " ";
    const glyphs = segment(text);
    const font = fontFor();
    const key = `${text}|${font(10)}|${settings.layout}|${settings.bands}|${settings.glyphScale}|${settings.spacing}`;
    if (key === layoutKey && atlas) return;
    layoutKey = key;
    atlas?.texture.dispose();
    atlas = buildAtlas(glyphs, font);
    material.uniforms.uAtlas.value = atlas.texture;
    const bandsWanted = Math.round(clamp(settings.bands, 4, MAX_BANDS));
    const spacingFactor = clamp(settings.spacing, 0.5, 3);
    const glyphHeight = ((Math.PI / bandsWanted) * clamp(settings.glyphScale, 0.2, 1.4)) / 0.72;
    const bandAttr: number[] = [];
    const thetaAttr: number[] = [];
    const phiAttr: number[] = [];
    const rectAttr: number[] = [];
    const sizeAttr: number[] = [];
    const advance = (glyph: string) => (atlas?.rects.get(glyph)?.advance ?? 0.32) * glyphHeight * 0.72;
    const push = (band: number, theta: number, phi: number, glyph: string) => {
      const rect = atlas?.rects.get(glyph);
      if (!rect) return;
      bandAttr.push(band);
      thetaAttr.push(theta);
      phiAttr.push(phi);
      rectAttr.push(rect.u, rect.v, rect.w, rect.h);
      const quadWidth = (rect.w * 1024 * glyphHeight) / ATLAS_HEIGHT;
      sizeAttr.push(quadWidth, glyphHeight);
    };
    if (settings.layout === "scatter") {
      const letters = glyphs.filter((glyph) => glyph.trim());
      const count = Math.round(clamp(bandsWanted * bandsWanted * 2.2, 60, 4000));
      const golden = Math.PI * (3 - Math.sqrt(5));
      for (let i = 0; i < count; i++) {
        const yv = 1 - (2 * (i + 0.5)) / count;
        const phi = Math.asin(yv);
        const theta = golden * i;
        const pick = Math.floor(Math.abs(Math.sin(i * 12.9898 + 78.233) * 43758.5453) % 1 * letters.length);
        push(0, theta, phi, letters[pick] ?? letters[0] ?? " ");
      }
      bandCount = 1;
    } else {
      const gap = advance(" ") * spacingFactor;
      const run = glyphs.reduce((sum, glyph) => sum + advance(glyph) * spacingFactor, 0) + gap;
      for (let band = 0; band < bandsWanted; band++) {
        const phi = -Math.PI / 2 + (Math.PI * (band + 0.5)) / bandsWanted;
        const ring = 2 * Math.PI * Math.cos(phi);
        if (ring < glyphHeight * 1.2) continue;
        let copies = Math.max(1, Math.round(ring / run));
        let stretch = ring / (copies * run);
        if (stretch < 0.82 && copies > 1) {
          copies -= 1;
          stretch = ring / (copies * run);
        }
        const fit = stretch > 1.35 && copies === 1 ? 1 : stretch;
        let cursor = 0;
        for (let copy = 0; copy < copies; copy++) {
          for (const glyph of glyphs) {
            const step = advance(glyph) * spacingFactor * fit;
            if (glyph.trim()) push(band, (cursor + step / 2) / Math.cos(phi), phi, glyph);
            cursor += step;
          }
          cursor += gap * fit;
          if (cursor > ring + 1e-6) break;
        }
      }
      bandCount = bandsWanted;
    }
    const next = new THREE.InstancedBufferGeometry();
    next.setAttribute("position", new THREE.Float32BufferAttribute(corners, 3));
    next.setAttribute("aBand", new THREE.InstancedBufferAttribute(new Float32Array(bandAttr), 1));
    next.setAttribute("aTheta", new THREE.InstancedBufferAttribute(new Float32Array(thetaAttr), 1));
    next.setAttribute("aPhi", new THREE.InstancedBufferAttribute(new Float32Array(phiAttr), 1));
    next.setAttribute("aRect", new THREE.InstancedBufferAttribute(new Float32Array(rectAttr), 4));
    next.setAttribute("aSize", new THREE.InstancedBufferAttribute(new Float32Array(sizeAttr), 2));
    next.instanceCount = bandAttr.length;
    geometry.dispose();
    geometry = next;
    mesh.geometry = next;
  };

  const orientation = () => {
    const settings = settingsRef.current;
    const tilt = (clamp(settings.tilt, -90, 90) * Math.PI) / 180;
    const pitch = -0.22;
    const ct = Math.cos(tilt);
    const st = Math.sin(tilt);
    const cs = Math.cos(spinAngle);
    const ss = Math.sin(spinAngle);
    const cp = Math.cos(pitch);
    const sp = Math.sin(pitch);
    const tiltMatrix = new THREE.Matrix3().set(ct, -st, 0, st, ct, 0, 0, 0, 1);
    const spinMatrix = new THREE.Matrix3().set(cs, 0, ss, 0, 1, 0, -ss, 0, cs);
    const pitchMatrix = new THREE.Matrix3().set(1, 0, 0, 0, cp, -sp, 0, sp, cp);
    return pitchMatrix.multiply(spinMatrix).multiply(tiltMatrix);
  };

  const apply = () => {
    const settings = settingsRef.current;
    rotation.copy(orientation());
    const front = parseColor(settings.colors[0], [1, 1, 1]);
    const back = parseColor(settings.colors[1], [0.48, 0.36, 1]);
    const u = material.uniforms;
    u.uScale.value = clamp(settings.size, 0.2, 1.4) * 0.92 * (height > width ? width / height : 1);
    u.uPerspective.value = clamp(settings.perspective, 0, 0.8);
    u.uAspect.value = width / height;
    u.uFront.value.set(front[0], front[1], front[2]);
    u.uBack.value.set(back[0], back[1], back[2]);
    u.uBackOpacity.value = clamp(settings.backOpacity, 0, 1);
  };

  const render = () => {
    build();
    apply();
    renderer.setRenderTarget(null);
    renderer.clear();
    material.uniforms.uSide.value = 0;
    renderer.render(scene, camera);
    material.uniforms.uSide.value = 1;
    renderer.autoClear = false;
    renderer.render(scene, camera);
    renderer.autoClear = true;
  };

  const step = (dt: number) => {
    const settings = settingsRef.current;
    if (settings.paused || settings.reduced) return;
    clock += dt;
    spinAngle += dt * clamp(settings.spin, -3, 3);
    for (let i = kicks.length - 1; i >= 0; i--) {
      const kick = kicks[i];
      if (kick.at > clock) continue;
      if (kick.band < bandCount) burst[kick.band] += kick.amount;
      kicks.splice(i, 1);
    }
    const fade = Math.exp(-dt / 0.3);
    const strength = Math.max(clamp(settings.pulseStrength, 0, 3), 0.01);
    const coupling = 7 * dt;
    if (bandCount > 2) {
      let previous = velocity[0];
      for (let k = 1; k < bandCount - 1; k++) {
        const current = velocity[k];
        velocity[k] += (previous + velocity[k + 1] - 2 * current) * coupling;
        previous = current;
      }
    }
    const flow = clamp(settings.flow, -3, 3);
    const friction = Math.exp(-dt / 1.4);
    for (let k = 0; k < bandCount; k++) {
      const direction = settings.alternate && k % 2 === 1 ? -1 : 1;
      angles[k] += (flow * 0.35 * direction + velocity[k] + burst[k]) * dt;
      velocity[k] *= friction;
      burst[k] *= fade;
      const target = clamp(Math.abs(burst[k]) / (7 * strength), 0, 1);
      swell[k] += (target - swell[k]) * (1 - Math.exp(-dt / 0.08));
    }
  };

  const tick = (now: number) => {
    raf = 0;
    if (destroyed) return;
    const dt = Math.min(0.05, Math.max(0, (now - last) / 1000));
    last = now;
    step(dt);
    render();
    const settings = settingsRef.current;
    if (visible && !document.hidden && !settings.paused && !settings.reduced) raf = requestAnimationFrame(tick);
  };

  function wake() {
    if (destroyed || raf || !visible) return;
    last = performance.now();
    raf = requestAnimationFrame(tick);
  }

  const resize = () => {
    const rect = root.getBoundingClientRect();
    width = Math.max(1, rect.width);
    height = Math.max(1, rect.height);
    pixelRatio = Math.min(window.devicePixelRatio || 1, 2) * clamp(settingsRef.current.quality, 0.25, 1);
    renderer.setPixelRatio(pixelRatio);
    renderer.setSize(width, height, false);
    render();
    wake();
  };

  const project = (clientX: number, clientY: number) => {
    const rect = root.getBoundingClientRect();
    const scale = material.uniforms.uScale.value as number;
    const persp = material.uniforms.uPerspective.value as number;
    const sx = ((clientX - rect.left) / rect.width) * 2 - 1;
    const sy = 1 - ((clientY - rect.top) / rect.height) * 2;
    let x = (sx * (width / height)) / scale;
    let y = sy / scale;
    let z = 0;
    for (let i = 0; i < 3; i++) {
      const r2 = x * x + y * y;
      if (r2 >= 1) return null;
      z = Math.sqrt(1 - r2);
      const depth = 1 - z * persp;
      x = ((sx * (width / height)) / scale) * depth;
      y = (sy / scale) * depth;
    }
    return new THREE.Vector3(x, y, z);
  };

  const onMove = (event: PointerEvent) => {
    const settings = settingsRef.current;
    if (!settings.interactive || settings.reduced || settings.paused || event.pointerType === "touch") return;
    const now = performance.now();
    const dtp = Math.max((now - pointer.t) / 1000, 1 / 240);
    const dx = event.clientX - pointer.x;
    const dy = event.clientY - pointer.y;
    const fresh = !pointer.inside || now - pointer.t > 120;
    pointer.x = event.clientX;
    pointer.y = event.clientY;
    pointer.t = now;
    pointer.inside = true;
    if (fresh) return;
    const hit = project(event.clientX, event.clientY);
    if (!hit) return;
    const local = hit.clone().applyMatrix3(rotation.clone().transpose());
    const phi = Math.asin(clamp(local.y, -1, 1));
    const band = bandAt(phi);
    if (band < 0 || band >= bandCount) return;
    const theta = Math.atan2(local.x, local.z);
    const along = new THREE.Vector3(Math.cos(theta), 0, -Math.sin(theta)).applyMatrix3(rotation);
    const rect = root.getBoundingClientRect();
    const pixels = ((material.uniforms.uScale.value as number) * rect.height) / 2;
    const screenAlong = new THREE.Vector2(along.x, -along.y);
    const length = screenAlong.length();
    if (length < 0.15) return;
    screenAlong.divideScalar(length);
    const push = (dx * screenAlong.x + dy * screenAlong.y) / dtp;
    const radians = push / (pixels * Math.max(Math.cos(phi), 0.25));
    const gain = clamp(settings.brush, 0, 3) * 0.6;
    velocity[band] += (radians - velocity[band]) * Math.min(1, dtp * 9) * gain;
    wake();
  };

  const bandAt = (phi: number) =>
    settingsRef.current.layout === "scatter" ? 0 : Math.floor(((phi + Math.PI / 2) / Math.PI) * bandCount);

  const pulse = (origin: number, strength: number) => {
    const settings = settingsRef.current;
    if (settings.reduced || settings.paused) return;
    const amount = clamp(strength, 0, 3) * 7;
    for (let k = 0; k < bandCount; k++) {
      const distance = Math.abs(k - origin);
      kicks.push({ band: k, at: clock + distance * 0.075, amount: amount * Math.exp(-distance / 14) });
    }
    wake();
  };

  const onLeave = () => {
    pointer.inside = false;
  };

  const onClick = (event: MouseEvent) => {
    const settings = settingsRef.current;
    if (!settings.interactive || !settings.clickPulse) return;
    const hit = project(event.clientX, event.clientY);
    if (!hit) return;
    const local = hit.applyMatrix3(rotation.clone().transpose());
    pulse(clamp(bandAt(Math.asin(clamp(local.y, -1, 1))), 0, bandCount - 1), settings.pulseStrength);
  };

  root.addEventListener("pointermove", onMove);
  root.addEventListener("pointerleave", onLeave);
  root.addEventListener("click", onClick);
  const resizeObserver = new ResizeObserver(resize);
  resizeObserver.observe(root);
  const intersection = new IntersectionObserver(
    (entries) => {
      visible = entries.some((entry) => entry.isIntersecting);
      if (visible) wake();
    },
    { rootMargin: "80px" },
  );
  intersection.observe(root);
  const onVisibility = () => {
    if (!document.hidden) wake();
  };
  document.addEventListener("visibilitychange", onVisibility);
  if (document.fonts?.ready)
    document.fonts.ready
      .then(() => {
        if (destroyed) return;
        layoutKey = "";
        render();
      })
      .catch(() => {});
  const onLost = (event: Event) => event.preventDefault();
  canvas.addEventListener("webglcontextlost", onLost);
  resize();

  return {
    sync: () => {
      const ratio = Math.min(window.devicePixelRatio || 1, 2) * clamp(settingsRef.current.quality, 0.25, 1);
      if (Math.abs(ratio - pixelRatio) > 1e-3) resize();
      else render();
      wake();
    },
    destroy: () => {
      destroyed = true;
      cancelAnimationFrame(raf);
      root.removeEventListener("pointermove", onMove);
      root.removeEventListener("pointerleave", onLeave);
      root.removeEventListener("click", onClick);
      document.removeEventListener("visibilitychange", onVisibility);
      canvas.removeEventListener("webglcontextlost", onLost);
      resizeObserver.disconnect();
      intersection.disconnect();
      atlas?.texture.dispose();
      geometry.dispose();
      material.dispose();
      renderer.dispose();
      renderer.forceContextLoss();
      canvas.remove();
    },
    pulse: (latitude: number) => {
      const phi = (clamp(latitude, -1, 1) * Math.PI) / 2;
      pulse(clamp(bandAt(phi), 0, bandCount - 1), settingsRef.current.pulseStrength);
    },
  };
};

const OrbitalType = forwardRef<OrbitalTypeHandle, OrbitalTypeProps>(function OrbitalType(
  {
    text = "IDEAS IN ORBIT ·",
    colors = ["#FFFFFF", "#7C5CFF"],
    fontFamily = "",
    fontWeight = 600,
    layout = "bands",
    bands = 18,
    glyphScale = 0.72,
    spacing = 1,
    tilt = 24,
    spin = 0.12,
    flow = 0.5,
    alternate = true,
    size = 0.82,
    perspective = 0.3,
    backOpacity = 0.3,
    interactive = true,
    brush = 1,
    clickPulse = true,
    pulseStrength = 1,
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
  const settingsRef = useRef<Settings>({
    text,
    colors,
    fontFamily,
    fontWeight,
    layout,
    bands,
    glyphScale,
    spacing,
    tilt,
    spin,
    flow,
    alternate,
    size,
    perspective,
    backOpacity,
    interactive,
    brush,
    clickPulse,
    pulseStrength,
    paused,
    quality,
    reduced,
  });

  useEffect(() => {
    settingsRef.current = {
      text,
      colors,
      fontFamily,
      fontWeight,
      layout,
      bands,
      glyphScale,
      spacing,
      tilt,
      spin,
      flow,
      alternate,
      size,
      perspective,
      backOpacity,
      interactive,
      brush,
      clickPulse,
      pulseStrength,
      paused,
      quality,
      reduced,
    };
    controllerRef.current?.sync();
  });

  useEffect(() => {
    const root = rootRef.current;
    if (!root) return;
    const controller = createGlobe(root, settingsRef);
    controllerRef.current = controller;
    return () => {
      controller?.destroy();
      controllerRef.current = null;
    };
  }, []);

  useImperativeHandle(
    ref,
    () => ({
      pulse: (latitude = 0) => controllerRef.current?.pulse(latitude),
    }),
    [],
  );

  return (
    <div
      ref={rootRef}
      role="img"
      aria-label={text}
      className={cn("relative isolate h-full min-h-[240px] w-full overflow-hidden", className)}
      style={style}
    >
      {children && <div className="relative z-10 h-full w-full">{children}</div>}
    </div>
  );
});

OrbitalType.displayName = "OrbitalType";

export { OrbitalType };
export default OrbitalType;
