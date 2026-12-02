import React from "react";
import {
  AbsoluteFill,
  Sequence,
  interpolate,
  spring,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import content from "./content.json";
import { Keyboard, KEYBOARD_COLUMNS, KeyColorFn } from "./Keyboard";

const FONT =
  '"Inter", "Segoe UI", "DejaVu Sans", "Helvetica Neue", Arial, sans-serif';

// Cronologia clipului (în cadre, la 30 fps).
export const HOOK = 90;
export const EVENT_LEN = 50;
export const EVENTS_LEN = EVENT_LEN * content.events.length;
export const DEVICES_LEN = 85;
export const CTA_LEN = 85;
export const TOTAL = HOOK + EVENTS_LEN + DEVICES_LEN + CTA_LEN;

type Effect = "pulse" | "flash" | "wave";

const hexToRgb = (hex: string) => {
  const n = parseInt(hex.replace("#", ""), 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
};

const rgba = (hex: string, a: number) => {
  const [r, g, b] = hexToRgb(hex);
  return `rgba(${r},${g},${b},${a.toFixed(3)})`;
};

const rainbow: (frame: number) => KeyColorFn = (frame) => (col) =>
  `hsl(${(col * 24 + frame * 6) % 360}, 95%, 60%)`;

const effectColor = (
  effect: Effect,
  color: string,
  frame: number,
): KeyColorFn => {
  if (effect === "flash") {
    const a = interpolate(frame, [0, 6, 40], [0.2, 1, 0.35], {
      extrapolateRight: "clamp",
    });
    return () => rgba(color, a);
  }
  if (effect === "wave") {
    return (col) => {
      // Valul traversează tastatura și o ia de la capăt.
      const span = KEYBOARD_COLUMNS + 10;
      const pos = ((frame / 30) * KEYBOARD_COLUMNS * 1.6) % span - 5;
      const d = Math.abs(col - pos);
      return rgba(color, Math.max(0.45, 1 - d / 5));
    };
  }
  const a = 0.75 + 0.25 * Math.sin((frame / 30) * Math.PI * 4);
  return () => rgba(color, a);
};

const Background: React.FC<{ color: string }> = ({ color }) => (
  <AbsoluteFill
    style={{
      background: `radial-gradient(circle at 50% 45%, ${rgba(color, 0.28)} 0%, #07070c 62%)`,
    }}
  />
);

const BigText: React.FC<{
  children: React.ReactNode;
  size: number;
  color?: string;
  delay?: number;
}> = ({ children, size, color = "#fff", delay = 0 }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const s = spring({ frame: frame - delay, fps, config: { damping: 14 } });
  return (
    <div
      style={{
        fontFamily: FONT,
        fontWeight: 800,
        fontSize: size,
        lineHeight: 1.15,
        color,
        textAlign: "center",
        whiteSpace: "pre-line",
        opacity: s,
        transform: `translateY(${(1 - s) * 60}px) scale(${0.9 + 0.1 * s})`,
        textShadow: `0 0 40px ${color === "#fff" ? "rgba(255,255,255,0.35)" : color}`,
      }}
    >
      {children}
    </div>
  );
};

const LED_COUNT = 24;

/** O bandă LED (ca WLED / Govee) colorată cu aceeași funcție ca tastatura. */
const LedStrip: React.FC<{ keyColor: KeyColorFn }> = ({ keyColor }) => (
  <div
    style={{
      display: "flex",
      gap: 14,
      padding: "18px 26px",
      borderRadius: 999,
      background: "#101017",
      boxShadow: "inset 0 2px 0 #2c2c38",
    }}
  >
    {Array.from({ length: LED_COUNT }, (_, i) => {
      const c = keyColor(((i + 0.5) / LED_COUNT) * KEYBOARD_COLUMNS, 0);
      return (
        <div
          key={i}
          style={{
            width: 22,
            height: 22,
            borderRadius: "50%",
            background: c,
            boxShadow: `0 0 22px 6px ${c}`,
          }}
        />
      );
    })}
  </div>
);

const KeyboardStage: React.FC<{ keyColor: KeyColorFn; glow: string }> = ({
  keyColor,
  glow,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const s = spring({ frame, fps, config: { damping: 18 } });
  return (
    <div
      style={{
        transform: `scale(${0.95 * (0.85 + 0.15 * s)}) perspective(1600px) rotateX(18deg)`,
      }}
    >
      <Keyboard keyColor={keyColor} glow={glow} />
      <div style={{ height: 110 }} />
      <div style={{ display: "flex", justifyContent: "center" }}>
        <LedStrip keyColor={keyColor} />
      </div>
    </div>
  );
};

const Hook: React.FC = () => {
  const frame = useCurrentFrame();
  return (
    <AbsoluteFill>
      <Background color={`#7a3cff`} />
      <AbsoluteFill
        style={{ alignItems: "center", justifyContent: "center", gap: 160 }}
      >
        <BigText size={92}>{content.hook}</BigText>
        <KeyboardStage keyColor={rainbow(frame)} glow="rgba(140,90,255,0.35)" />
      </AbsoluteFill>
    </AbsoluteFill>
  );
};

const EventScene: React.FC<{ label: string; color: string; effect: Effect }> = ({
  label,
  color,
  effect,
}) => {
  const frame = useCurrentFrame();
  const flashOverlay =
    effect === "flash"
      ? interpolate(frame, [0, 3, 18], [0, 0.85, 0], {
          extrapolateRight: "clamp",
        })
      : 0;
  return (
    <AbsoluteFill>
      <Background color={color} />
      <AbsoluteFill
        style={{ alignItems: "center", justifyContent: "center", gap: 150 }}
      >
        <div
          style={{
            fontFamily: FONT,
            fontSize: 40,
            fontWeight: 700,
            letterSpacing: 8,
            color: "#9a9ab0",
          }}
        >
          ÎN JOC
        </div>
        <BigText size={110} color={color}>
          {label}
        </BigText>
        <KeyboardStage
          keyColor={effectColor(effect, color, frame)}
          glow={rgba(color, 0.4)}
        />
      </AbsoluteFill>
      <AbsoluteFill style={{ background: "#fff", opacity: flashOverlay }} />
    </AbsoluteFill>
  );
};

const Devices: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  return (
    <AbsoluteFill>
      <Background color="#00c2ff" />
      <AbsoluteFill
        style={{
          alignItems: "center",
          justifyContent: "center",
          gap: 70,
          padding: 80,
        }}
      >
        <BigText size={88}>{content.devicesTitle}</BigText>
        <div
          style={{
            display: "flex",
            flexWrap: "wrap",
            justifyContent: "center",
            gap: 28,
          }}
        >
          {content.devices.map((d, i) => {
            const s = spring({
              frame: frame - 10 - i * 5,
              fps,
              config: { damping: 12 },
            });
            const hue = (i * 50 + frame * 4) % 360;
            return (
              <div
                key={d}
                style={{
                  fontFamily: FONT,
                  fontSize: 50,
                  fontWeight: 700,
                  color: "#fff",
                  padding: "22px 40px",
                  borderRadius: 999,
                  border: `4px solid hsl(${hue},95%,60%)`,
                  boxShadow: `0 0 30px hsl(${hue},95%,55%)`,
                  background: "rgba(10,10,18,0.75)",
                  opacity: s,
                  transform: `scale(${s})`,
                }}
              >
                {d}
              </div>
            );
          })}
        </div>
      </AbsoluteFill>
    </AbsoluteFill>
  );
};

const Cta: React.FC = () => {
  const frame = useCurrentFrame();
  const hue = (frame * 5) % 360;
  const brandColor = `hsl(${hue}, 95%, 62%)`;
  return (
    <AbsoluteFill>
      <Background color="#7a3cff" />
      <AbsoluteFill
        style={{ alignItems: "center", justifyContent: "center", gap: 50 }}
      >
        <BigText size={150} color={brandColor}>
          {content.brand}
        </BigText>
        <BigText size={56} delay={8}>
          {content.tagline}
        </BigText>
        <div style={{ height: 60 }} />
        <BigText size={46} color="#b9b9cc" delay={18}>
          {content.cta}
        </BigText>
      </AbsoluteFill>
    </AbsoluteFill>
  );
};

export const AiColorsPromo: React.FC = () => {
  return (
    <AbsoluteFill style={{ background: "#07070c" }}>
      <Sequence durationInFrames={HOOK}>
        <Hook />
      </Sequence>
      {content.events.map((e, i) => (
        <Sequence key={e.label} from={HOOK + i * EVENT_LEN} durationInFrames={EVENT_LEN}>
          <EventScene label={e.label} color={e.color} effect={e.effect as Effect} />
        </Sequence>
      ))}
      <Sequence from={HOOK + EVENTS_LEN} durationInFrames={DEVICES_LEN}>
        <Devices />
      </Sequence>
      <Sequence from={HOOK + EVENTS_LEN + DEVICES_LEN} durationInFrames={CTA_LEN}>
        <Cta />
      </Sequence>
    </AbsoluteFill>
  );
};
