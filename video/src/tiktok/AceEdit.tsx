import React from "react";
import {
  AbsoluteFill,
  OffthreadVideo,
  Sequence,
  interpolate,
  spring,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";

/*
 * Varianta „cu mai mult impact” a clipului TikTok cu ACE-ul.
 * Sursa: public/tiktok/original.mp4 (576×1024, 30 fps, gameplay-ul e o bandă 576×324 la y=350).
 */

const SRC = staticFile("tiktok/original.mp4");
const FPS = 30;
const SRC_DURATION = 1532; // cadre (51.08 s)

// Momentele kill-urilor în clipul original (secunde), citite din killfeed.
const KILLS = [4.3, 9.3, 11.3, 44.4, 46.9];

// Teaser-ul de la început: finalul (kill-ul 5 + „round win”), apoi „de la început”.
const TEASER_FROM = 45.3;
export const TEASER = 75;
export const TOTAL = TEASER + SRC_DURATION;

const FONT = '"Inter", "Segoe UI", "DejaVu Sans", Arial, sans-serif';
const GOLD = "#ffc531";
const RED = "#ff2e4d";

// Geometria sursei.
const SRC_W = 576;
const GP_Y = 350; // unde începe gameplay-ul în sursă
const GP_H = 324;

// Geometria ieșirii (1080×1920).
const GP_CROP_X = 48; // tai puțin din margini ca gameplay-ul să fie mai mare
const GP_SCALE = 1080 / (SRC_W - 2 * GP_CROP_X); // 2.25
const GP_TOP = 520;
const GP_OUT_H = Math.round(GP_H * GP_SCALE); // 729
const BAND_SCALE = 1080 / SRC_W; // 1.875 pentru textele originale

const clamp = { extrapolateLeft: "clamp", extrapolateRight: "clamp" } as const;

/** O „fereastră” în video-ul sursă: arată zona sursei (sx, sy) la (x, y) cu scara dată. */
const Window: React.FC<{
  trimBefore: number;
  x: number;
  y: number;
  w: number;
  h: number;
  sx: number;
  sy: number;
  scale: number;
  muted?: boolean;
  style?: React.CSSProperties;
  innerStyle?: React.CSSProperties;
}> = ({ trimBefore, x, y, w, h, sx, sy, scale, muted = true, style, innerStyle }) => (
  <div style={{ position: "absolute", left: x, top: y, width: w, height: h, overflow: "hidden", ...style }}>
    <div
      style={{
        position: "absolute",
        left: -sx * scale,
        top: -sy * scale,
        width: SRC_W * scale,
        height: 1024 * scale,
        ...innerStyle,
      }}
    >
      <OffthreadVideo
        src={SRC}
        trimBefore={trimBefore}
        muted={muted}
        style={{ width: "100%", height: "100%" }}
      />
    </div>
  </div>
);

/** Cât de „proaspăt” e un kill: 1 în cadrul kill-ului, scade spre 0. */
const killPulse = (frame: number, killFrames: number[], len = 10) => {
  let p = 0;
  for (const k of killFrames) {
    if (frame >= k && frame < k + len) p = Math.max(p, 1 - (frame - k) / len);
  }
  return p;
};

/** Toate straturile unui segment din sursă. `srcStart` e în secunde. */
const Layers: React.FC<{ srcStart: number; teaser?: boolean; hideBottomAfter?: number }> = ({
  srcStart,
  teaser,
  hideBottomAfter = Infinity,
}) => {
  const frame = useCurrentFrame();
  const trimBefore = Math.round(srcStart * FPS);
  const killFrames = KILLS.map((k) => Math.round((k - srcStart) * FPS));
  const pulse = killPulse(frame, killFrames);
  const zoom = 1 + 0.12 * pulse * pulse;
  const shake = pulse > 0 ? Math.sin(frame * 2.7) * 10 * pulse : 0;

  return (
    <AbsoluteFill style={{ background: "#000" }}>
      {/* fundal: gameplay-ul mărit și încețoșat, ca să nu mai fie negru */}
      <div style={{ position: "absolute", inset: 0, overflow: "hidden" }}>
        <div
          style={{
            position: "absolute",
            left: 0,
            top: 0,
            width: 270,
            height: 480,
            transform: "scale(4)",
            transformOrigin: "0 0",
            filter: "blur(6px) brightness(0.38) saturate(1.3)",
          }}
        >
          <Window
            trimBefore={trimBefore}
            x={-60}
            y={0}
            w={390}
            h={480}
            sx={0}
            sy={GP_Y}
            scale={480 / GP_H}
          />
        </div>
      </div>

      {/* textele originale de sus (ex. „Când intră melodia...”), negrul devine transparent */}
      {!teaser && (
        <Window
          trimBefore={trimBefore}
          x={0}
          y={230}
          w={1080}
          h={GP_TOP - 230}
          sx={0}
          sy={180}
          scale={BAND_SCALE}
          style={{ mixBlendMode: "screen" }}
        />
      )}

      {/* gameplay-ul, mare, cu „punch” și tremur la fiecare kill */}
      <div
        style={{
          position: "absolute",
          left: 0,
          top: GP_TOP,
          width: 1080,
          height: GP_OUT_H,
          overflow: "hidden",
          boxShadow: "0 0 60px rgba(0,0,0,0.8)",
          borderTop: `4px solid ${pulse > 0 ? GOLD : "rgba(255,255,255,0.15)"}`,
          borderBottom: `4px solid ${pulse > 0 ? GOLD : "rgba(255,255,255,0.15)"}`,
        }}
      >
        <div style={{ position: "absolute", inset: 0, transform: `translateX(${shake}px) scale(${zoom})` }}>
          <Window
            trimBefore={trimBefore}
            x={0}
            y={0}
            w={1080}
            h={GP_OUT_H}
            sx={GP_CROP_X}
            sy={GP_Y}
            scale={GP_SCALE}
            muted={false}
            innerStyle={{ filter: "contrast(1.08) saturate(1.15)" }}
          />
        </div>
        <AbsoluteFill style={{ background: "#fff", opacity: pulse > 0.6 ? (pulse - 0.6) * 1.2 : 0 }} />
      </div>

      {/* subtitrările originale de jos */}
      {!teaser && frame < hideBottomAfter && (
        <Window
          trimBefore={trimBefore}
          x={0}
          y={GP_TOP + GP_OUT_H}
          w={1080}
          h={1920 - GP_TOP - GP_OUT_H}
          sx={0}
          sy={GP_Y + GP_H}
          scale={BAND_SCALE}
          style={{ mixBlendMode: "screen" }}
        />
      )}
    </AbsoluteFill>
  );
};

/** Contorul de kill-uri de sus: 5 sloturi care se aprind. */
const KillCounter: React.FC = () => {
  const frame = useCurrentFrame(); // relativ la începutul clipului principal
  const { fps } = useVideoConfig();
  const killFrames = KILLS.map((k) => Math.round(k * FPS));
  const done = killFrames.filter((k) => frame >= k).length;
  const left = 5 - done;
  return (
    <div
      style={{
        position: "absolute",
        top: 50,
        left: 0,
        right: 0,
        display: "flex",
        flexDirection: "column",
        alignItems: "center",
        gap: 14,
        fontFamily: FONT,
      }}
    >
      <div style={{ display: "flex", gap: 16 }}>
        {killFrames.map((k, i) => {
          const s = frame >= k ? spring({ frame: frame - k, fps, config: { damping: 9 } }) : 0;
          const on = frame >= k;
          return (
            <div
              key={i}
              style={{
                width: 84,
                height: 84,
                borderRadius: 20,
                border: `5px solid ${on ? GOLD : "rgba(255,255,255,0.35)"}`,
                background: on ? GOLD : "rgba(0,0,0,0.45)",
                transform: `scale(${on ? 0.8 + 0.2 * s + (1 - s) * 0.5 : 1})`,
                boxShadow: on ? `0 0 30px ${GOLD}` : "none",
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
                fontSize: 46,
                fontWeight: 900,
                color: on ? "#1a1200" : "rgba(255,255,255,0.5)",
              }}
            >
              {on ? "✕" : i + 1}
            </div>
          );
        })}
      </div>
      <div
        style={{
          fontSize: 40,
          fontWeight: 900,
          color: "#fff",
          letterSpacing: 2,
          textShadow: "0 3px 12px rgba(0,0,0,0.9)",
        }}
      >
        {done === 0
          ? "MIZA: SKIN DE 10€ DACĂ ÎI SCOT PE TOȚI"
          : left > 0
            ? `${done}/5 · MAI SUNT ${left}`
            : "5/5 · ACE!"}
      </div>
    </div>
  );
};

/** „ACE!” mare după ultimul kill. */
const AceBurst: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const s = spring({ frame, fps, config: { damping: 8 } });
  const s2 = spring({ frame: frame - 12, fps, config: { damping: 12 } });
  const glow = 0.6 + 0.4 * Math.sin(frame / 4);
  return (
    <AbsoluteFill
      style={{
        alignItems: "center",
        justifyContent: "flex-start",
        paddingTop: GP_TOP + GP_OUT_H + 60,
        fontFamily: FONT,
      }}
    >
      <div
        style={{
          fontSize: 230,
          fontWeight: 900,
          color: GOLD,
          transform: `scale(${s}) rotate(${(1 - s) * -12}deg)`,
          textShadow: `0 0 ${60 * glow}px ${GOLD}, 0 8px 0 #7a4b00`,
          lineHeight: 1,
        }}
      >
        ACE!
      </div>
      <div
        style={{
          marginTop: 30,
          fontSize: 60,
          fontWeight: 900,
          color: "#fff",
          background: RED,
          padding: "16px 36px",
          borderRadius: 18,
          opacity: s2,
          transform: `translateY(${(1 - s2) * 40}px)`,
        }}
      >
        Skin-ul de 10€ e al meu
      </div>
    </AbsoluteFill>
  );
};

/** Textul de cârlig din teaser + trecerea „de la început”. */
const TeaserOverlay: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const s = spring({ frame, fps, config: { damping: 12 } });
  const rewind = interpolate(frame, [TEASER - 14, TEASER - 4, TEASER], [0, 1, 0.9], clamp);
  return (
    <AbsoluteFill style={{ fontFamily: FONT }}>
      <div
        style={{
          position: "absolute",
          top: 110,
          left: 50,
          right: 50,
          textAlign: "center",
          fontSize: 70,
          fontWeight: 900,
          lineHeight: 1.15,
          whiteSpace: "nowrap",
          color: "#fff",
          textShadow: "0 4px 20px rgba(0,0,0,0.9)",
          opacity: s,
          transform: `scale(${0.85 + 0.15 * s})`,
        }}
      >
        Mi-a promis skin de <span style={{ color: GOLD }}>10€</span>
        <br />
        dacă îi scot pe <span style={{ color: RED }}>toți 5</span>…
      </div>
      <AbsoluteFill
        style={{
          background: `rgba(0,0,0,${0.75 * rewind})`,
          alignItems: "center",
          justifyContent: "center",
        }}
      >
        <div
          style={{
            fontSize: 96,
            fontWeight: 900,
            color: "#fff",
            opacity: rewind,
            letterSpacing: 4,
            transform: `scale(${1 + 0.1 * rewind})`,
          }}
        >
          ◀◀ DE LA ÎNCEPUT
        </div>
      </AbsoluteFill>
    </AbsoluteFill>
  );
};

export const AceEdit: React.FC = () => {
  const ace = Math.round(KILLS[4] * FPS);
  return (
    <AbsoluteFill style={{ background: "#000" }}>
      <Sequence durationInFrames={TEASER}>
        <Layers srcStart={TEASER_FROM} teaser />
        <TeaserOverlay />
      </Sequence>
      <Sequence from={TEASER} durationInFrames={SRC_DURATION}>
        <Layers srcStart={0} hideBottomAfter={ace + 4} />
        <KillCounter />
        <Sequence from={ace + 4}>
          <AceBurst />
        </Sequence>
      </Sequence>
    </AbsoluteFill>
  );
};
