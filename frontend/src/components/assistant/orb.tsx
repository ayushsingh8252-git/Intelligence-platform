"use client";

import * as React from "react";
import { cn } from "@/lib/format";

export type OrbMode = "idle" | "armed" | "listening" | "thinking" | "speaking" | "error";

/** Live signal the orb reads every frame without re-rendering React: 0..1 microphone level and a TTS pulse. */
export interface OrbSignal {
  mic: number;
  speak: number;
}

interface Palette {
  blobs: string[];
  wave: string[];
}

const PALETTE: Palette = {
  blobs: ["#ff2d95", "#22d3ee", "#7c3aed", "#2a4eef", "#fe7a3d", "#00e5a0"],
  wave: ["#5ee7ff", "#ff4fb3", "#8b7bff"],
};
const ERROR_PALETTE: Palette = {
  blobs: ["#ff3b3b", "#ff7a59", "#b4232a", "#ff4f8b", "#ff9a5c", "#e0484f"],
  wave: ["#ff9a9a", "#ff6b6b", "#ffb38a"],
};

/** Per-mode targets: overall energy, swirl speed, wave amplitude, size. */
const TARGET: Record<OrbMode, { energy: number; speed: number; wave: number; scale: number }> = {
  idle: { energy: 0.3, speed: 0.3, wave: 0, scale: 0.92 },
  armed: { energy: 0.3, speed: 0.4, wave: 0.08, scale: 0.94 },
  listening: { energy: 0.65, speed: 0.9, wave: 0.35, scale: 1 },
  thinking: { energy: 0.55, speed: 2.2, wave: 0.18, scale: 0.96 },
  speaking: { energy: 0.6, speed: 1.1, wave: 0.3, scale: 0.98 },
  error: { energy: 0.35, speed: 0.3, wave: 0.05, scale: 0.92 },
};

function hexA(hex: string, a: number): string {
  const n = parseInt(hex.slice(1), 16);
  return `rgba(${(n >> 16) & 255},${(n >> 8) & 255},${n & 255},${Math.max(0, Math.min(1, a)).toFixed(3)})`;
}

interface Live {
  energy: number;
  speed: number;
  wave: number;
  scale: number;
  level: number;
  phase: number;
  t: number;
}

function draw(ctx: CanvasRenderingContext2D, size: number, s: Live, mode: OrbMode) {
  const pal = mode === "error" ? ERROR_PALETTE : PALETTE;
  const c = size / 2;
  const R = size * 0.36 * s.scale * (1 + s.level * 0.16);
  ctx.clearRect(0, 0, size, size);

  // outer glow
  ctx.globalCompositeOperation = "source-over";
  const halo = ctx.createRadialGradient(c, c, R * 0.6, c, c, size * 0.5);
  halo.addColorStop(0, hexA(pal.blobs[3], 0.28 + s.energy * 0.3 + s.level * 0.3));
  halo.addColorStop(0.45, hexA(pal.blobs[0], 0.1 + s.level * 0.18));
  halo.addColorStop(1, "rgba(0,0,0,0)");
  ctx.fillStyle = halo;
  ctx.fillRect(0, 0, size, size);

  // fluid sphere outline: a circle perturbed by a few slowly-rotating harmonics
  const wobble = 0.018 + s.energy * 0.03 + s.level * 0.09;
  ctx.save();
  ctx.beginPath();
  const steps = 72;
  for (let i = 0; i <= steps; i++) {
    const a = (i / steps) * Math.PI * 2;
    const r =
      R *
      (1 +
        wobble * Math.sin(3 * a + s.phase * 1.3) +
        wobble * 0.6 * Math.sin(5 * a - s.phase * 1.7 + 1.1) +
        wobble * 0.4 * Math.sin(2 * a + s.phase * 0.8 + 2.3));
    const x = c + Math.cos(a) * r;
    const y = c + Math.sin(a) * r;
    if (i === 0) ctx.moveTo(x, y);
    else ctx.lineTo(x, y);
  }
  ctx.closePath();
  const base = ctx.createRadialGradient(c - R * 0.25, c - R * 0.3, R * 0.1, c, c, R * 1.05);
  base.addColorStop(0, "#1b1f3b");
  base.addColorStop(1, "#04050c");
  ctx.fillStyle = base;
  ctx.fill();
  ctx.clip();

  // swirling colour blobs, additive
  ctx.globalCompositeOperation = "lighter";
  const n = pal.blobs.length;
  for (let i = 0; i < n; i++) {
    const k = i / n;
    const ang = s.phase * (0.6 + k * 0.5) * (i % 2 ? -1 : 1) + k * Math.PI * 2;
    const orbit = R * (0.32 + 0.22 * Math.sin(s.phase * 0.7 + i * 1.7) + s.level * 0.15);
    const x = c + Math.cos(ang) * orbit;
    const y = c + Math.sin(ang * 1.12) * orbit * 0.9;
    const br = R * (0.62 + 0.18 * Math.sin(s.phase * 0.9 + i) + s.level * 0.25);
    const g = ctx.createRadialGradient(x, y, 0, x, y, br);
    const alpha = 0.32 + s.energy * 0.42 + s.level * 0.25;
    g.addColorStop(0, hexA(pal.blobs[i], alpha));
    g.addColorStop(0.55, hexA(pal.blobs[i], alpha * 0.35));
    g.addColorStop(1, hexA(pal.blobs[i], 0));
    ctx.fillStyle = g;
    ctx.beginPath();
    ctx.arc(x, y, br, 0, Math.PI * 2);
    ctx.fill();
  }

  // Siri-style waves through the middle, driven by the live level
  const amp = R * (s.wave * 0.35 + s.level * 0.55);
  if (amp > 0.5) {
    ctx.lineWidth = Math.max(1, size * 0.012);
    for (let w = 0; w < pal.wave.length; w++) {
      ctx.beginPath();
      const freq = 1.6 + w * 0.55;
      const off = s.phase * (2.2 + w * 0.7) + w * 1.9;
      for (let i = 0; i <= 60; i++) {
        const u = i / 60; // 0..1 across the sphere
        const x = c - R + u * 2 * R;
        const att = Math.pow(Math.sin(u * Math.PI), 2); // pinned at both ends
        const y = c + Math.sin(u * Math.PI * 2 * freq + off) * amp * att * (1 - w * 0.22);
        if (i === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      }
      ctx.strokeStyle = hexA(pal.wave[w], 0.55 + s.level * 0.4);
      ctx.stroke();
    }
  }

  // glass highlight + rim
  ctx.globalCompositeOperation = "source-over";
  const hl = ctx.createRadialGradient(c - R * 0.38, c - R * 0.48, 0, c - R * 0.38, c - R * 0.48, R * 0.75);
  hl.addColorStop(0, "rgba(255,255,255,0.38)");
  hl.addColorStop(1, "rgba(255,255,255,0)");
  ctx.fillStyle = hl;
  ctx.fillRect(0, 0, size, size);
  ctx.restore();

  ctx.beginPath();
  ctx.arc(c, c, R * (1 + wobble * 0.2), 0, Math.PI * 2);
  ctx.strokeStyle = `rgba(255,255,255,${(0.14 + s.level * 0.3).toFixed(3)})`;
  ctx.lineWidth = Math.max(1, size * 0.008);
  ctx.stroke();
}

/**
 * A fluid, glowing, multi-colour orb drawn on a canvas at display refresh rate. It idles softly, swells and ripples
 * with the live microphone level while listening, spins while thinking, and pulses with speech while talking.
 * Only the canvas repaints; React does not re-render per frame. Honours prefers-reduced-motion with a still frame.
 */
export function Orb({
  mode,
  signal,
  size = 56,
  className,
}: {
  mode: OrbMode;
  signal: React.RefObject<OrbSignal>;
  size?: number;
  className?: string;
}) {
  const canvasRef = React.useRef<HTMLCanvasElement>(null);
  const modeRef = React.useRef(mode);
  React.useEffect(() => {
    modeRef.current = mode;
  }, [mode]);

  React.useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    canvas.width = Math.round(size * dpr);
    canvas.height = Math.round(size * dpr);
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)");
    const s: Live = { ...TARGET[modeRef.current], level: 0, phase: Math.random() * 10, t: performance.now() };
    let raf = 0;

    const frame = (now: number) => {
      const dt = Math.min(0.05, (now - s.t) / 1000);
      s.t = now;
      const m = modeRef.current;
      const tg = TARGET[m];
      const k = 1 - Math.pow(0.002, dt); // frame-rate independent easing
      s.energy += (tg.energy - s.energy) * k;
      s.speed += (tg.speed - s.speed) * k;
      s.wave += (tg.wave - s.wave) * k;
      s.scale += (tg.scale - s.scale) * k;
      const sig = signal.current;
      const target =
        m === "listening" || m === "armed"
          ? Math.min(1, (sig?.mic ?? 0) * (m === "armed" ? 0.5 : 1.15))
          : m === "speaking"
            ? Math.min(1, 0.25 + (sig?.speak ?? 0) * 0.75)
            : m === "thinking"
              ? 0.12 + 0.08 * Math.sin(now / 260)
              : 0;
      // fast attack, slower release, like a VU meter
      s.level += (target - s.level) * (target > s.level ? 1 - Math.pow(0.00001, dt) : 1 - Math.pow(0.02, dt));
      if (sig) sig.speak *= Math.pow(0.12, dt); // TTS word pulses decay
      s.phase += dt * s.speed;
      draw(ctx, size, s, m);
      raf = requestAnimationFrame(frame);
    };

    const still = () => {
      const tg = TARGET[modeRef.current];
      Object.assign(s, tg, { level: modeRef.current === "listening" ? 0.25 : 0 });
      draw(ctx, size, s, modeRef.current);
    };

    let stillTimer: ReturnType<typeof setInterval> | null = null;
    const startLoop = () => {
      cancelAnimationFrame(raf);
      if (stillTimer) clearInterval(stillTimer);
      stillTimer = null;
      if (reduce.matches) {
        still();
        stillTimer = setInterval(still, 400); // picks up mode changes without animating
      } else {
        s.t = performance.now();
        raf = requestAnimationFrame(frame);
      }
    };
    startLoop();
    reduce.addEventListener("change", startLoop);
    return () => {
      cancelAnimationFrame(raf);
      if (stillTimer) clearInterval(stillTimer);
      reduce.removeEventListener("change", startLoop);
    };
  }, [size, signal]);

  return (
    <canvas
      ref={canvasRef}
      aria-hidden
      className={cn("pointer-events-none block", className)}
      style={{ width: size, height: size }}
    />
  );
}
