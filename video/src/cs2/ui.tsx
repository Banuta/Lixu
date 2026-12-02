import React from "react";
import { spring, useCurrentFrame, useVideoConfig } from "remotion";

export const FONT =
  '"Inter", "Segoe UI", "DejaVu Sans", "Helvetica Neue", Arial, sans-serif';

export const ACCENT = "#ff9f1c"; // portocaliu „tactic”
export const GOOD = "#2ee66b";
export const BAD = "#ff3b3b";
export const MUTED = "#8b93a7";
export const BG = "#0a0c10";

export const rgba = (hex: string, a: number) => {
  const n = parseInt(hex.replace("#", ""), 16);
  return `rgba(${(n >> 16) & 255},${(n >> 8) & 255},${n & 255},${a.toFixed(3)})`;
};

/** Progres 0→1 cu arc (pentru intrări). */
export const useSpring = (delay = 0, damping = 14) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  return spring({ frame: frame - delay, fps, config: { damping } });
};

export const Pop: React.FC<{
  children: React.ReactNode;
  delay?: number;
  style?: React.CSSProperties;
}> = ({ children, delay = 0, style }) => {
  const s = useSpring(delay);
  return (
    <div
      style={{
        opacity: s,
        transform: `translateY(${(1 - s) * 50}px) scale(${0.92 + 0.08 * s})`,
        ...style,
      }}
    >
      {children}
    </div>
  );
};

/** Fundal întunecat cu grilă discretă și o lumină în culoarea scenei. */
export const TacticalBg: React.FC<{ color?: string }> = ({ color = ACCENT }) => {
  const frame = useCurrentFrame();
  return (
    <div
      style={{
        position: "absolute",
        inset: 0,
        background: `radial-gradient(circle at 50% 42%, ${rgba(color, 0.16)} 0%, ${BG} 60%)`,
      }}
    >
      <div
        style={{
          position: "absolute",
          inset: 0,
          backgroundImage:
            "linear-gradient(rgba(255,255,255,0.035) 1px, transparent 1px), linear-gradient(90deg, rgba(255,255,255,0.035) 1px, transparent 1px)",
          backgroundSize: "60px 60px",
          backgroundPosition: `0 ${frame * 0.6}px`,
        }}
      />
    </div>
  );
};

/** Țintă simplă: patru linii și un punct. */
export const Crosshair: React.FC<{
  x: number;
  y: number;
  color: string;
  size?: number;
}> = ({ x, y, color, size = 26 }) => {
  const g = size * 0.35;
  const w = 6;
  return (
    <g stroke={color} strokeWidth={w} strokeLinecap="round">
      <line x1={x - g - size} y1={y} x2={x - g} y2={y} />
      <line x1={x + g} y1={y} x2={x + g + size} y2={y} />
      <line x1={x} y1={y - g - size} x2={x} y2={y - g} />
      <line x1={x} y1={y + g} x2={x} y2={y + g + size} />
      <circle cx={x} cy={y} r={3} fill={color} stroke="none" />
    </g>
  );
};
