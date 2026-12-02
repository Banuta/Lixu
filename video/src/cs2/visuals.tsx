import React from "react";
import { interpolate, useCurrentFrame } from "remotion";
import { ACCENT, BAD, Crosshair, FONT, GOOD, MUTED, rgba } from "./ui";

const W = 900;
const H = 760;
const clamp = { extrapolateLeft: "clamp", extrapolateRight: "clamp" } as const;

const Frame: React.FC<{ children: React.ReactNode }> = ({ children }) => (
  <svg
    width={W}
    height={H}
    viewBox={`0 0 ${W} ${H}`}
    style={{ overflow: "visible", fontFamily: FONT }}
  >
    <rect
      x={4}
      y={4}
      width={W - 8}
      height={H - 8}
      rx={36}
      fill="rgba(16,19,26,0.85)"
      stroke="rgba(255,255,255,0.08)"
      strokeWidth={3}
    />
    {children}
  </svg>
);

const Label: React.FC<{ x: number; y: number; color: string; text: string; size?: number; anchor?: "start" | "middle" | "end" }> = ({
  x,
  y,
  color,
  text,
  size = 36,
  anchor = "middle",
}) => (
  <text x={x} y={y} fill={color} fontSize={size} fontWeight={800} textAnchor={anchor}>
    {text}
  </text>
);

/** Silueta unui adversar (cap + corp), simplă și originală. */
const Enemy: React.FC<{ x: number; y: number; opacity?: number }> = ({ x, y, opacity = 1 }) => (
  <g opacity={opacity}>
    <circle cx={x} cy={y} r={34} fill="#c9cfdb" />
    <rect x={x - 52} y={y + 42} width={104} height={190} rx={40} fill="#c9cfdb" />
  </g>
);

/* 1. Ținta la nivelul capului */
export const CrosshairVisual: React.FC = () => {
  const f = useCurrentFrame();
  const headY = 300;
  const floorY = 600;
  const wallX = 560;
  // 0–35: ținta jos (greșit) · 35–55: urcă · 70+: inamicul iese de după perete
  const cy = interpolate(f, [35, 55], [floorY, headY], clamp);
  const good = f > 50;
  const peek = interpolate(f, [68, 82], [wallX + 90, wallX - 70], clamp);
  const hit = f > 86;
  return (
    <Frame>
      {/* podea și perete */}
      <rect x={40} y={660} width={W - 80} height={6} fill="rgba(255,255,255,0.12)" />
      <defs>
        <clipPath id="peekClip">
          <rect x={0} y={0} width={wallX} height={H} />
        </clipPath>
      </defs>
      <g clipPath="url(#peekClip)">
        <Enemy x={peek} y={headY} />
      </g>
      <rect x={wallX} y={110} width={300} height={556} fill="#2a3040" />
      <rect x={wallX} y={110} width={14} height={556} fill="#3a4256" />
      {/* linia capului */}
      <line
        x1={60}
        y1={headY}
        x2={wallX - 10}
        y2={headY}
        stroke={GOOD}
        strokeWidth={4}
        strokeDasharray="18 14"
        opacity={interpolate(f, [40, 55], [0, 0.7], clamp)}
      />
      <Label x={70} y={headY - 26} color={GOOD} text="nivelul capului" size={30} anchor="start" />
      <Crosshair x={wallX - 70} y={cy} color={good ? GOOD : BAD} />
      {!good && <Label x={wallX - 70} y={floorY + 80} color={BAD} text="✗ în podea" />}
      {hit && (
        <g opacity={interpolate(f, [86, 110], [1, 0], clamp)}>
          <circle cx={wallX - 70} cy={headY} r={interpolate(f, [86, 100], [20, 70], clamp)} fill="none" stroke={GOOD} strokeWidth={6} />
          <Label x={wallX - 70} y={headY - 90} color={GOOD} text="HEADSHOT" size={44} />
        </g>
      )}
    </Frame>
  );
};

/* 2. Counter-strafe */
const Key: React.FC<{ x: number; y: number; k: string; on: boolean }> = ({ x, y, k, on }) => (
  <g>
    <rect
      x={x}
      y={y}
      width={120}
      height={120}
      rx={20}
      fill={on ? ACCENT : "#1d222d"}
      stroke={on ? ACCENT : "#3a4256"}
      strokeWidth={4}
      style={{ filter: on ? `drop-shadow(0 0 18px ${ACCENT})` : undefined }}
    />
    <text x={x + 60} y={y + 80} fontSize={60} fontWeight={800} textAnchor="middle" fill={on ? "#111" : "#e8ebf2"}>
      {k}
    </text>
  </g>
);

export const StrafeVisual: React.FC = () => {
  const f = useCurrentFrame();
  const aOn = f < 45;
  const dOn = f >= 45 && f < 55;
  const speed = interpolate(f, [0, 10, 45, 56], [0, 1, 1, 0], clamp);
  const spread = 30 + speed * 170;
  const fired = f > 64;
  const cx = 600;
  const cy = 330;
  return (
    <Frame>
      <Key x={80} y={120} k="A" on={aOn} />
      <Key x={230} y={120} k="D" on={dOn} />
      <Label x={80} y={330} color={MUTED} text="VITEZĂ" size={30} anchor="start" />
      <rect x={80} y={350} width={270} height={34} rx={17} fill="#1d222d" />
      <rect x={80} y={350} width={270 * speed} height={34} rx={17} fill={speed > 0.05 ? BAD : GOOD} />
      <Label
        x={80}
        y={450}
        color={speed > 0.05 ? BAD : GOOD}
        text={speed > 0.05 ? "în mișcare" : "oprit ✓"}
        size={40}
        anchor="start"
      />
      {/* conul de precizie */}
      <circle cx={cx} cy={cy} r={spread} fill={rgba(speed > 0.05 ? BAD : GOOD, 0.12)} stroke={speed > 0.05 ? BAD : GOOD} strokeWidth={4} strokeDasharray="12 10" />
      <Crosshair x={cx} y={cy} color="#e8ebf2" size={22} />
      <Label x={cx} y={cy + 260} color={MUTED} text="precizia primului glonț" size={30} />
      {fired && (
        <g>
          <circle cx={cx} cy={cy} r={12} fill={GOOD} />
          <circle cx={cx} cy={cy} r={interpolate(f, [64, 80], [12, 60], clamp)} fill="none" stroke={GOOD} strokeWidth={4} opacity={interpolate(f, [64, 85], [1, 0], clamp)} />
          <Label x={W / 2} y={680} color={GOOD} text="Foc! Exact în centru" size={44} />
        </g>
      )}
    </Frame>
  );
};

/* 3. Rafale vs spray */
const Target: React.FC<{ x: number; y: number }> = ({ x, y }) => (
  <g>
    {[150, 105, 60].map((r, i) => (
      <circle key={r} cx={x} cy={y} r={r} fill={i % 2 ? "#232a37" : "#1a1f29"} stroke="#3a4256" strokeWidth={3} />
    ))}
    <circle cx={x} cy={y} r={16} fill="#3a4256" />
  </g>
);

// Puncte fixe (nu aleatoare), ca randarea să fie mereu identică.
const SPRAY = [
  [0, 4], [6, -10], [-4, -30], [10, -52], [-14, -74], [22, -92], [-26, -110], [34, -124], [-40, -140], [48, -150],
];
const BURST = [
  [0, 2], [5, -8], [-6, -4], [3, 8], [-4, -12], [8, 0], [-8, 6], [2, -14], [6, 12],
];

export const BurstVisual: React.FC = () => {
  const f = useCurrentFrame();
  const lx = 240;
  const rx = 660;
  const ty = 380;
  const sprayN = Math.min(SPRAY.length, Math.max(0, Math.floor((f - 10) / 4)));
  // rafale: 3 gloanțe, pauză, 3 gloanțe, pauză...
  const burstN = (() => {
    const t = f - 10;
    if (t < 0) return 0;
    const group = Math.floor(t / 22);
    const inGroup = Math.min(3, Math.floor((t % 22) / 4) + 1);
    return Math.min(BURST.length, group * 3 + inGroup);
  })();
  return (
    <Frame>
      <Label x={lx} y={120} color={BAD} text="Spray ✗" size={44} />
      <Label x={rx} y={120} color={GOOD} text="Rafale ✓" size={44} />
      <Target x={lx} y={ty} />
      <Target x={rx} y={ty} />
      {SPRAY.slice(0, sprayN).map(([dx, dy], i) => (
        <circle key={i} cx={lx + dx * 1.3} cy={ty + dy * 1.3} r={11} fill={BAD} />
      ))}
      {BURST.slice(0, burstN).map(([dx, dy], i) => (
        <circle key={i} cx={rx + dx * 1.3} cy={ty + dy * 1.3} r={11} fill={GOOD} />
      ))}
      <Label x={lx} y={650} color={MUTED} text="urcă și se împrăștie" size={30} />
      <Label x={rx} y={650} color={MUTED} text="rămâne pe țintă" size={30} />
    </Frame>
  );
};

/* 4. Smoke */
export const SmokeVisual: React.FC = () => {
  const f = useCurrentFrame();
  const from = { x: 160, y: 620 };
  const to = { x: 560, y: 300 };
  const t = interpolate(f, [10, 50], [0, 1], clamp);
  const gx = from.x + (to.x - from.x) * t;
  const gy = from.y + (to.y - from.y) * t - Math.sin(t * Math.PI) * 220;
  const smoke = interpolate(f, [50, 75], [0, 1], clamp);
  const enemy = { x: 760, y: 170 };
  const blocked = smoke > 0.6;
  return (
    <Frame>
      {/* hartă văzută de sus, abstractă */}
      {[
        [60, 60, 260, 180],
        [380, 60, 120, 140],
        [60, 420, 160, 120],
        [640, 420, 200, 280],
        [300, 520, 180, 180],
      ].map(([x, y, w, h], i) => (
        <rect key={i} x={x} y={y} width={w} height={h} rx={14} fill="#232a37" stroke="#3a4256" strokeWidth={3} />
      ))}
      {/* linia de foc a inamicului */}
      <line x1={enemy.x} y1={enemy.y} x2={from.x} y2={from.y} stroke={blocked ? MUTED : BAD} strokeWidth={5} strokeDasharray="16 12" opacity={blocked ? 0.25 : 0.9} />
      <circle cx={enemy.x} cy={enemy.y} r={24} fill={BAD} />
      <Label x={enemy.x} y={enemy.y - 40} color={BAD} text="inamic" size={28} />
      <circle cx={from.x} cy={from.y} r={24} fill={GOOD} />
      <Label x={from.x} y={from.y + 64} color={GOOD} text="tu" size={28} />
      {/* traiectoria grenadei */}
      {t > 0 && t < 1 && <circle cx={gx} cy={gy} r={14} fill="#e8ebf2" />}
      {smoke > 0 && (
        <g opacity={0.92}>
          {[
            [0, 0, 1],
            [-60, -20, 0.8],
            [55, -30, 0.85],
            [-30, 45, 0.75],
            [45, 40, 0.8],
          ].map(([dx, dy, s], i) => (
            <circle key={i} cx={to.x + dx * smoke} cy={to.y + dy * smoke} r={95 * s * smoke} fill="#b9c0cc" opacity={0.75} />
          ))}
        </g>
      )}
      {blocked && <Label x={to.x} y={to.y + 8} color="#1a1f29" text="linie închisă" size={34} />}
    </Frame>
  );
};

/* 5. Comunicare */
const CALL = "B, doi. Unul e la 20 HP.";

export const CommsVisual: React.FC = () => {
  const f = useCurrentFrame();
  const chars = Math.floor(interpolate(f, [12, 55], [0, CALL.length], clamp));
  const pulse = 1 + 0.08 * Math.sin(f / 3);
  return (
    <Frame>
      {/* microfon */}
      <g transform={`translate(160 250) scale(${chars < CALL.length ? pulse : 1})`}>
        <circle r={90} fill={rgba(ACCENT, 0.18)} stroke={ACCENT} strokeWidth={5} />
        <rect x={-24} y={-50} width={48} height={74} rx={24} fill={ACCENT} />
        <path d="M -40 10 Q -40 52 0 52 Q 40 52 40 10" fill="none" stroke={ACCENT} strokeWidth={7} />
        <line x1={0} y1={52} x2={0} y2={70} stroke={ACCENT} strokeWidth={7} />
      </g>
      {/* bula de mesaj */}
      <rect x={290} y={170} width={560} height={160} rx={30} fill="#1d222d" stroke={ACCENT} strokeWidth={4} />
      <text x={325} y={268} fontSize={44} fontWeight={800} fill="#e8ebf2">
        {CALL.slice(0, chars)}
        {chars < CALL.length && f % 16 < 8 ? "|" : ""}
      </text>
      {/* ce conține un call bun */}
      {[
        ["UNDE", "B"],
        ["CÂȚI", "doi"],
        ["HP", "20"],
      ].map(([k, v], i) => (
        <g key={k} opacity={interpolate(f, [60 + i * 8, 70 + i * 8], [0, 1], clamp)}>
          <rect x={90 + i * 250} y={450} width={220} height={200} rx={26} fill="#1a1f29" stroke={GOOD} strokeWidth={4} />
          <Label x={200 + i * 250} y={525} color={MUTED} text={k} size={32} />
          <Label x={200 + i * 250} y={600} color={GOOD} text={v} size={56} />
        </g>
      ))}
    </Frame>
  );
};

export const VISUALS: Record<string, React.FC> = {
  crosshair: CrosshairVisual,
  strafe: StrafeVisual,
  burst: BurstVisual,
  smoke: SmokeVisual,
  comms: CommsVisual,
};
