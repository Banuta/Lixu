import React from "react";
import { AbsoluteFill, Sequence, interpolate, useCurrentFrame } from "remotion";
import content from "./content.json";
import { ACCENT, BG, Crosshair, FONT, MUTED, Pop, TacticalBg, rgba } from "./ui";
import { VISUALS } from "./visuals";

// Cronologia (cadre la 30 fps).
export const HOOK = 90;
export const TIP_LEN = 120;
export const CTA = 100;
export const TOTAL = HOOK + TIP_LEN * content.tips.length + CTA;

const Hook: React.FC = () => {
  const f = useCurrentFrame();
  const zoom = interpolate(f, [0, 25], [3, 1], { extrapolateRight: "clamp" });
  const rot = interpolate(f, [0, 25], [-45, 0], { extrapolateRight: "clamp" });
  return (
    <AbsoluteFill>
      <TacticalBg />
      <AbsoluteFill style={{ alignItems: "center", justifyContent: "center", gap: 90 }}>
        <svg width={420} height={420} viewBox="-210 -210 420 420">
          <g transform={`scale(${zoom}) rotate(${rot})`}>
            <circle r={150} fill="none" stroke={rgba(ACCENT, 0.5)} strokeWidth={6} />
            <Crosshair x={0} y={0} color={ACCENT} size={60} />
          </g>
        </svg>
        <Pop delay={10}>
          <div
            style={{
              fontFamily: FONT,
              fontWeight: 900,
              fontSize: 104,
              lineHeight: 1.1,
              color: "#fff",
              textAlign: "center",
              whiteSpace: "pre-line",
              textShadow: `0 0 40px ${rgba(ACCENT, 0.45)}`,
            }}
          >
            {content.hook}
          </div>
        </Pop>
      </AbsoluteFill>
    </AbsoluteFill>
  );
};

const Progress: React.FC<{ index: number }> = ({ index }) => (
  <div style={{ display: "flex", gap: 14, position: "absolute", top: 120, left: 80, right: 80 }}>
    {content.tips.map((_, i) => (
      <div
        key={i}
        style={{
          flex: 1,
          height: 10,
          borderRadius: 5,
          background: i <= index ? ACCENT : "rgba(255,255,255,0.15)",
        }}
      />
    ))}
  </div>
);

const TipScene: React.FC<{ index: number }> = ({ index }) => {
  const tip = content.tips[index];
  const Visual = VISUALS[tip.visual];
  return (
    <AbsoluteFill>
      <TacticalBg />
      <Progress index={index} />
      <AbsoluteFill
        style={{
          alignItems: "center",
          justifyContent: "center",
          gap: 56,
          padding: "0 70px",
          fontFamily: FONT,
        }}
      >
        <Pop style={{ display: "flex", alignItems: "center", gap: 30 }}>
          <div
            style={{
              width: 120,
              height: 120,
              borderRadius: 28,
              background: ACCENT,
              color: "#111",
              fontSize: 76,
              fontWeight: 900,
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              flexShrink: 0,
            }}
          >
            {index + 1}
          </div>
          <div style={{ fontSize: 70, fontWeight: 900, color: "#fff", lineHeight: 1.1 }}>
            {tip.title}
          </div>
        </Pop>
        <Pop delay={6}>
          <Visual />
        </Pop>
        <Pop delay={14}>
          <div
            style={{
              fontSize: 46,
              fontWeight: 600,
              color: "#d7dbe6",
              lineHeight: 1.3,
              textAlign: "center",
            }}
          >
            {tip.text}
          </div>
        </Pop>
      </AbsoluteFill>
    </AbsoluteFill>
  );
};

const Cta: React.FC = () => (
  <AbsoluteFill>
    <TacticalBg />
    <AbsoluteFill
      style={{ alignItems: "center", justifyContent: "center", gap: 60, fontFamily: FONT }}
    >
      <Pop>
        <div
          style={{
            fontSize: 100,
            fontWeight: 900,
            color: "#fff",
            textAlign: "center",
            whiteSpace: "pre-line",
            lineHeight: 1.1,
          }}
        >
          {content.ctaTitle}
        </div>
      </Pop>
      <Pop delay={10}>
        <div
          style={{
            fontSize: 52,
            fontWeight: 800,
            color: "#111",
            background: ACCENT,
            padding: "24px 48px",
            borderRadius: 999,
          }}
        >
          {content.ctaSub}
        </div>
      </Pop>
      <Pop delay={20}>
        <div style={{ fontSize: 44, fontWeight: 700, color: MUTED }}>{content.ctaNext}</div>
      </Pop>
    </AbsoluteFill>
  </AbsoluteFill>
);

export const Cs2Tips: React.FC = () => (
  <AbsoluteFill style={{ background: BG }}>
    <Sequence durationInFrames={HOOK}>
      <Hook />
    </Sequence>
    {content.tips.map((t, i) => (
      <Sequence key={t.title} from={HOOK + i * TIP_LEN} durationInFrames={TIP_LEN}>
        <TipScene index={i} />
      </Sequence>
    ))}
    <Sequence from={HOOK + TIP_LEN * content.tips.length} durationInFrames={CTA}>
      <Cta />
    </Sequence>
  </AbsoluteFill>
);
