import React from "react";

export type KeyColorFn = (col: number, row: number) => string;

// Rândurile unei tastaturi simplificate: lățimea fiecărei taste, în unități.
const ROWS: number[][] = [
  [1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 2],
  [1.5, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1.5],
  [1.75, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 2.25],
  [2.25, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 2.75],
  [1.25, 1.25, 1.25, 6.25, 1.25, 1.25, 1.25, 1.25],
];

const UNIT = 62;
const GAP = 8;

export const Keyboard: React.FC<{ keyColor: KeyColorFn; glow: string }> = ({
  keyColor,
  glow,
}) => {
  return (
    <div
      style={{
        padding: 26,
        borderRadius: 34,
        background: "linear-gradient(180deg, #1b1b24 0%, #101017 100%)",
        boxShadow: `0 0 120px 10px ${glow}, inset 0 2px 0 #2c2c38`,
        display: "flex",
        flexDirection: "column",
        gap: GAP,
      }}
    >
      {ROWS.map((row, r) => {
        let x = 0;
        return (
          <div key={r} style={{ display: "flex", gap: GAP }}>
            {row.map((w, c) => {
              // Coloana „logică” a tastei (centrul ei), ca efectele de val să curgă uniform.
              const center = x + w / 2;
              x += w;
              const color = keyColor(center, r);
              return (
                <div
                  key={c}
                  style={{
                    width: w * UNIT + (w - 1) * GAP,
                    height: UNIT,
                    borderRadius: 12,
                    background: "#14141b",
                    border: `3px solid ${color}`,
                    boxShadow: `0 0 18px ${color}, inset 0 0 14px ${color}`,
                  }}
                />
              );
            })}
          </div>
        );
      })}
    </div>
  );
};

/** Lățimea tastaturii în unități de tastă (pentru efectele de val). */
export const KEYBOARD_COLUMNS = 15;
