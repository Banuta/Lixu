import React from "react";
import { Composition } from "remotion";
import { AiColorsPromo, TOTAL } from "./AiColorsPromo";

export const RemotionRoot: React.FC = () => (
  <Composition
    id="AiColorsPromo"
    component={AiColorsPromo}
    durationInFrames={TOTAL}
    fps={30}
    width={1080}
    height={1920}
  />
);
