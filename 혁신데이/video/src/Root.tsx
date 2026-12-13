import { Composition } from "remotion";
import { Booth, totalFrames } from "./Booth";
import { FPS } from "./scenes";

export const RemotionRoot: React.FC = () => {
  return (
    <Composition
      id="Booth"
      component={Booth}
      durationInFrames={totalFrames}
      fps={FPS}
      width={1920}
      height={1080}
    />
  );
};
