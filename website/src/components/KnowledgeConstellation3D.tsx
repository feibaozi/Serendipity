import React, { useEffect, useRef } from 'react';
import * as THREE from 'three';

interface KnowledgeConstellation3DProps {
  theme: 'light' | 'dark';
  className?: string;
}

/**
 * Subtle, architectural 3D WebGL Industry-Chain Constellation for the Hero backdrop.
 * Represents canonical standard objects & directional business edges floating in precision space.
 */
export function KnowledgeConstellation3D({ theme, className }: KnowledgeConstellation3DProps) {
  const hostRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const host = hostRef.current;
    if (!host) return;

    const prefersReduced =
      typeof window !== 'undefined' &&
      window.matchMedia &&
      window.matchMedia('(prefers-reduced-motion: reduce)').matches;

    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, powerPreference: 'high-performance' });
    } catch {
      return;
    }

    const isLight = theme === 'light';
    const dpr = Math.min(window.devicePixelRatio || 1, 1.75);
    renderer.setPixelRatio(dpr);
    renderer.setClearColor(0x000000, 0);
    host.innerHTML = '';
    host.appendChild(renderer.domElement);

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(48, 1, 0.1, 100);
    camera.position.set(0, 0.4, 13.5);

    const group = new THREE.Group();
    scene.add(group);

    // Deterministic seeded PRNG for consistent architectural lattice
    let seed = 20261231;
    const rand = () => {
      seed = (seed * 1664525 + 1013904223) >>> 0;
      return seed / 4294967296;
    };

    const NODE_COUNT = 54;
    const positions = new Float32Array(NODE_COUNT * 3);
    const colors = new Float32Array(NODE_COUNT * 3);
    const nodeVecs: THREE.Vector3[] = [];

    const cTeal = new THREE.Color(isLight ? '#0d7a72' : '#2dd4bf');
    const cNavy = new THREE.Color(isLight ? '#1e3a5f' : '#38bdf8');
    const cAmber = new THREE.Color(isLight ? '#b45309' : '#f59e0b');

    for (let i = 0; i < NODE_COUNT; i++) {
      // Distribute in an elongated horizontal elliptical shell behind Hero
      const theta = rand() * Math.PI * 2;
      const phi = Math.acos(2 * rand() - 1);
      const r = 3.2 + rand() * 4.4;
      const x = r * Math.sin(phi) * Math.cos(theta) * 1.65;
      const y = r * Math.sin(phi) * Math.sin(theta) * 0.72;
      const z = r * Math.cos(phi) * 0.75 - 1.2;

      positions[i * 3] = x;
      positions[i * 3 + 1] = y;
      positions[i * 3 + 2] = z;
      nodeVecs.push(new THREE.Vector3(x, y, z));

      const pick = rand();
      const c = pick < 0.55 ? cTeal : pick < 0.85 ? cNavy : cAmber;
      colors[i * 3] = c.r;
      colors[i * 3 + 1] = c.g;
      colors[i * 3 + 2] = c.b;
    }

    const nodeGeo = new THREE.BufferGeometry();
    nodeGeo.setAttribute('position', new THREE.BufferAttribute(positions, 3));
    nodeGeo.setAttribute('color', new THREE.BufferAttribute(colors, 3));
    const nodeMat = new THREE.PointsMaterial({
      size: isLight ? 0.16 : 0.18,
      vertexColors: true,
      transparent: true,
      opacity: isLight ? 0.72 : 0.88,
      sizeAttenuation: true,
    });
    const points = new THREE.Points(nodeGeo, nodeMat);
    group.add(points);

    // Build sparse edges between close semantic neighbors
    const linePositions: number[] = [];
    const lineColors: number[] = [];
    for (let i = 0; i < NODE_COUNT; i++) {
      let links = 0;
      for (let j = i + 1; j < NODE_COUNT && links < 3; j++) {
        const dist = nodeVecs[i].distanceTo(nodeVecs[j]);
        if (dist < 3.45) {
          linePositions.push(
            nodeVecs[i].x,
            nodeVecs[i].y,
            nodeVecs[i].z,
            nodeVecs[j].x,
            nodeVecs[j].y,
            nodeVecs[j].z,
          );
          const edgeCol = dist < 2.15 ? cTeal : cNavy;
          lineColors.push(edgeCol.r, edgeCol.g, edgeCol.b, edgeCol.r, edgeCol.g, edgeCol.b);
          links++;
        }
      }
    }

    const lineGeo = new THREE.BufferGeometry();
    lineGeo.setAttribute('position', new THREE.Float32BufferAttribute(linePositions, 3));
    lineGeo.setAttribute('color', new THREE.Float32BufferAttribute(lineColors, 3));
    const lineMat = new THREE.LineBasicMaterial({
      vertexColors: true,
      transparent: true,
      opacity: isLight ? 0.22 : 0.28,
    });
    const lines = new THREE.LineSegments(lineGeo, lineMat);
    group.add(lines);

    // Subtle precision orbital meridian ring
    const ringGeo = new THREE.RingGeometry(5.6, 5.63, 96);
    const ringMat = new THREE.MeshBasicMaterial({
      color: isLight ? '#0d7a72' : '#2dd4bf',
      side: THREE.DoubleSide,
      transparent: true,
      opacity: isLight ? 0.1 : 0.14,
    });
    const ring = new THREE.Mesh(ringGeo, ringMat);
    ring.rotation.x = Math.PI * 0.42;
    ring.rotation.y = 0.18;
    group.add(ring);

    const resize = () => {
      const w = host.clientWidth || 1200;
      const h = host.clientHeight || 640;
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
      renderer.setSize(w, h, false);
      renderer.domElement.style.width = '100%';
      renderer.domElement.style.height = '100%';
    };
    resize();

    const ro = new ResizeObserver(resize);
    ro.observe(host);

    const pointer = { tx: 0, ty: 0, x: 0, y: 0 };
    const onPointerMove = (e: PointerEvent) => {
      const nx = (e.clientX / Math.max(window.innerWidth, 1)) * 2 - 1;
      const ny = (e.clientY / Math.max(window.innerHeight, 1)) * 2 - 1;
      pointer.tx = nx * 0.28;
      pointer.ty = ny * 0.18;
    };
    window.addEventListener('pointermove', onPointerMove, { passive: true });

    let rafId = 0;
    const clock = new THREE.Clock();

    const renderFrame = () => {
      const t = clock.getElapsedTime();
      pointer.x += (pointer.tx - pointer.x) * 0.04;
      pointer.y += (pointer.ty - pointer.y) * 0.04;

      if (!prefersReduced) {
        group.rotation.y = t * 0.045 + pointer.x;
        group.rotation.x = Math.sin(t * 0.12) * 0.05 + pointer.y;
        ring.rotation.z = t * 0.025;
      }

      renderer.render(scene, camera);
      if (!prefersReduced) {
        rafId = window.requestAnimationFrame(renderFrame);
      }
    };
    renderFrame();

    return () => {
      if (rafId) window.cancelAnimationFrame(rafId);
      window.removeEventListener('pointermove', onPointerMove);
      ro.disconnect();
      nodeGeo.dispose();
      nodeMat.dispose();
      lineGeo.dispose();
      lineMat.dispose();
      ringGeo.dispose();
      ringMat.dispose();
      renderer.dispose();
      if (renderer.domElement.parentNode === host) {
        host.removeChild(renderer.domElement);
      }
    };
  }, [theme]);

  return (
    <div
      ref={hostRef}
      aria-hidden="true"
      className={className}
      style={{ pointerEvents: 'none' }}
    />
  );
}
