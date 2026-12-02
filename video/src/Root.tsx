import React from "react";
import { Composition } from "remotion";
import { AiColorsPromo, TOTAL } from "./AiColorsPromo";
import { Cs2Tips, TOTAL as CS2_TOTAL } from "./cs2/Cs2Tips";
import { AceEdit, TOTAL as ACE_TOTAL } from "./tiktok/AceEdit";

export const RemotionRoot: React.FC = () => (
  <>
    <Composition
      id="AceEdit"
      component={AceEdit}
      durationInFrames={ACE_TOTAL}
      fps={30}
      width={1080}
      height={1920}
    />
    <Composition
      id="Cs2Tips"
      component={Cs2Tips}
      durationInFrames={CS2_TOTAL}
      fps={30}
      width={1080}
      height={1920}
    />
    <Composition
      id="AiColorsPromo"
      component={AiColorsPromo}
      durationInFrames={TOTAL}
      fps={30}
      width={1080}
      height={1920}
    />
  </>
);
