// 전체 편집. 컷 순서·길이·자막은 아래 cuts에서 고친다. (docs/scenario.md 7차안과 맞춘다)
import { AbsoluteFill, Easing, Img, Sequence, Series, interpolate, staticFile, useCurrentFrame } from "remotion";
import { Bar, Count, DashboardMock, EndCard, FloorPlan, Flow, JamSplit, LogoCard, SearchMock, Stage, TeamChips } from "./Graphics";
import { AMBER, DEEP, FONT, RED, b2bBoxes, barBox, camBoxes, fallBox, sections, siteBoxes, sparkBox } from "./scenes";
import v2cBoxes from "./v2cBoxes.json";
import {
  AlarmFrame,
  Badge,
  Caption,
  CctvFrame,
  ChapterIntro,
  Chrome,
  DetectBox,
  INTRO_HOLD,
  INTRO_IN,
  INTRO_TOTAL,
  Media,
  clamp,
  glass,
} from "./ui";

// 블록 첫 컷은 여는 화면에 가려지는 만큼 길게 잡는다
const PAD = INTRO_HOLD;
const WAIT = PAD - 4; // 영상이 돌기 시작하는 때
const CAP = PAD + 8; // 자막이 나오는 때

// 영상 안에서 일이 벌어지는 때(30fps 프레임). 영상을 바꾸면 다시 맞춘다.
const ALARM_1B = 50;
const FALL_2D = 66;

// 1c·2c 여러 작업 현장을 차례로 보여 준다. detect가 켜지면 감지 박스를 얹는다.
const SITES = [
  { src: "stills/v1c_1.jpg", name: "체크인 키오스크 정비" },
  { src: "stills/s1c_2.jpg", name: "창가 고소 작업" },
  { src: "stills/v1c_3.jpg", name: "탑승교 바닥 보수" },
  { src: "stills/v1c_4.jpg", name: "야간 출입문 정비" },
  { src: "stills/v1c_5.jpg", name: "교통센터 승강기 정비" },
];
const Sites: React.FC<{ dur: number; sec: number; detect?: boolean }> = ({ dur, sec, detect }) => {
  const frame = useCurrentFrame();
  const each = dur / SITES.length;
  return (
    <AbsoluteFill style={{ backgroundColor: DEEP }}>
      {SITES.map((site, i) => {
        const start = i * each;
        if (frame < start - 1) return null;
        const wipe = i === 0 ? 0 : interpolate(frame, [start, start + 20], [100, 0], { ...clamp, easing: Easing.inOut(Easing.cubic) });
        const scale = interpolate(frame, [start, start + each + 20], detect ? [1.02, 1.1] : [1.12, 1.02], clamp);
        const tag = interpolate(frame, [start + 8, start + 22], [0, 1], clamp);
        return (
          <AbsoluteFill key={site.src} style={{ clipPath: `inset(0 0 0 ${wipe}%)` }}>
            <AbsoluteFill style={{ transform: `scale(${scale})` }}>
              <Img
                src={staticFile(site.src)}
                style={{ width: "100%", height: "100%", objectFit: "cover", filter: "contrast(1.06) saturate(1.1)" }}
              />
              {detect
                ? siteBoxes[i].map((box, j) => (
                    <Sequence key={box.label + j} from={Math.round(start)} layout="none">
                      <DetectBox box={box} at={16 + j * 12} size={26} pulse={box.color === RED} />
                    </Sequence>
                  ))
                : null}
            </AbsoluteFill>
            <div
              style={{
                ...glass,
                position: "absolute",
                right: 84,
                top: 136,
                padding: "12px 30px",
                fontSize: 46,
                fontWeight: 800,
                opacity: tag,
                transform: `translateX(${(1 - tag) * 40}px)`,
              }}
            >
              <span style={{ color: sections[sec].accent, marginRight: 16 }}>
                {i + 1}/{SITES.length}
              </span>
              {site.name}
            </div>
          </AbsoluteFill>
        );
      })}
      <AbsoluteFill
        style={{
          background:
            "linear-gradient(to top, rgba(3,12,26,0.6) 0%, rgba(3,12,26,0.3) 20%, rgba(3,12,26,0) 40%), linear-gradient(to bottom, rgba(3,12,26,0.7) 0%, rgba(3,12,26,0) 17%)",
        }}
      />
    </AbsoluteFill>
  );
};

// 2c 다섯 장면: 1c와 다른 곳에서, AI 카메라가 '무엇을' 알아보는지 보여 준다.
// 1~4는 ajh에서 만든 클립(seq/v2c_N, 30fps 91장), 5는 정지 이미지. 감지 박스는 tools/v2c_boxes.py 추론 결과.
const DETECT_SCENES = [
  { seq: "v2c_1", name: "수하물 수취대 정비" },
  // 2는 여객이 구역으로 다가오는 장면이라 AIoT 4개가 처음부터 빨간불(seq/v2c_2_red, tools/cone_alarm.py). 박스 좌표는 장면 번호로 찾으므로 그대로 쓴다.
  { seq: "v2c_2_red", name: "면세점 앞 바닥 보수" },
  { seq: "v2c_3", name: "출국장 안내판 고소 작업" },
  { seq: "v2c_4", name: "혼잡한 입국장" },
  { still: "stills/v2c_5.jpg", name: "심야 탑승구" },
];
type TrackEntry = [number, number, number, number, string, string, number] | null;
const v2c = v2cBoxes as unknown as Record<string, { n: number; tracks: TrackEntry[][] }>;

// 클립은 0.5배속으로 재생한다(장면 하나 6.4초). 박스도 같은 속도로 따라간다.
const CLIP_RATE = 0.5;

const TrackBox: React.FC<{ track: TrackEntry[]; n: number; at: number }> = ({ track, n, at }) => {
  const frame = useCurrentFrame();
  const e = track[Math.min(Math.max(0, Math.round(frame * CLIP_RATE)), n - 1)];
  if (!e) return null;
  const first = Math.round(track.findIndex((t) => t) / CLIP_RATE);
  const red = e[5] === RED;
  return (
    <DetectBox
      box={{ x: e[0], y: e[1], w: e[2], h: e[3], label: e[4], color: e[5] }}
      at={Math.max(at, first)}
      pulse={e[6] === 1}
      tag={e[4] === "안전모" || e[1] < 0.15 ? "right" : "top"}
      size={red ? 30 : e[4] === "안전모" ? 18 : 22}
    />
  );
};

const DetectScenes: React.FC<{ dur: number; sec: number }> = ({ dur, sec }) => {
  const frame = useCurrentFrame();
  const each = dur / DETECT_SCENES.length;
  return (
    <AbsoluteFill style={{ backgroundColor: DEEP }}>
      {DETECT_SCENES.map((s, i) => {
        const start = i * each;
        if (frame < start - 1) return null;
        const local = frame - start;
        const data = v2c[String(i + 1)];
        const wipe = i === 0 ? 0 : interpolate(frame, [start, start + 20], [100, 0], { ...clamp, easing: Easing.inOut(Easing.cubic) });
        const scale = interpolate(frame, [start, start + each + 20], [1.0, 1.06], clamp);
        const tag = interpolate(frame, [start + 8, start + 22], [0, 1], clamp);
        const src = s.seq
          ? `seq/${s.seq}/${String(Math.min(Math.max(0, Math.round(local * CLIP_RATE)), data.n - 1)).padStart(3, "0")}.jpg`
          : s.still!;
        return (
          <AbsoluteFill key={s.name} style={{ clipPath: `inset(0 0 0 ${wipe}%)` }}>
            <AbsoluteFill style={{ transform: `scale(${scale})` }}>
              <Img src={staticFile(src)} style={{ width: "100%", height: "100%", objectFit: "cover", filter: "contrast(1.06) saturate(1.1)" }} />
              <Sequence from={Math.round(start)} layout="none">
                {data.tracks.map((t, j) => (
                  <TrackBox key={j} track={t} n={data.n} at={12 + j * 4} />
                ))}
              </Sequence>
            </AbsoluteFill>
            <div
              style={{
                ...glass,
                position: "absolute",
                right: 84,
                top: 136,
                padding: "12px 30px",
                fontSize: 46,
                fontWeight: 800,
                opacity: tag,
                transform: `translateX(${(1 - tag) * 40}px)`,
              }}
            >
              <span style={{ color: sections[sec].accent, marginRight: 16 }}>
                {i + 1}/{DETECT_SCENES.length}
              </span>
              {s.name}
            </div>
          </AbsoluteFill>
        );
      })}
      <AbsoluteFill
        style={{
          background:
            "linear-gradient(to top, rgba(3,12,26,0.6) 0%, rgba(3,12,26,0.3) 20%, rgba(3,12,26,0) 40%), linear-gradient(to bottom, rgba(3,12,26,0.7) 0%, rgba(3,12,26,0) 17%)",
        }}
      />
    </AbsoluteFill>
  );
};

type CutDef = { id: string; sec: number; frames: number; light?: boolean; el: (dur: number) => React.ReactNode };

const cuts: CutDef[] = [
  // 0. 여는 장면
  {
    id: "0a",
    sec: 0,
    frames: 156,
    el: (d) => (
      <>
        <Media clip="clips/s0a.mp4" dur={d} zoom={[1.0, 1.04]} origin="60% 60%" />
        <Caption
          sec={0}
          dur={d}
          lines={[
            {
              text: "작업 구역을 지키던 건 라바콘뿐…",
              parts: [{ t: "작업 구역을 지키던 건 " }, { t: "라바콘", color: "#ff8a3c", big: true }, { t: "뿐…" }],
            },
          ]}
        />
      </>
    ),
  },
  {
    id: "0b",
    sec: 0,
    frames: 156,
    el: (d) => (
      <>
        <Media clip="clips/s0b.mp4" dur={d} zoom={[1.04, 1.0]} origin="60% 60%" />
        <Caption sec={0} dur={d} lines={[{ text: "아무도 관심 없습니다" }]} />
      </>
    ),
  },
  {
    id: "0c",
    sec: 0,
    frames: 180,
    el: (d) => (
      <>
        <Media clip="clips/s0c.mp4" dur={d} zoom={[1.06, 1.0]} />
        <Caption
          sec={0}
          dur={d}
          lines={[{ text: "막을 방법이 없을까요?", parts: [{ t: "막을 방법이 없을까요" }, { t: "?", color: "#ffd23c", big: true }] }]}
        />
      </>
    ),
  },
  // 1. 현장 센싱
  {
    id: "1a",
    sec: 1,
    frames: PAD + 176,
    el: (d) => (
      <>
        <Media clip="clips/s1a.mp4" dur={d} from={10} delay={WAIT} zoom={[1.0, 1.08]} />
        <Caption sec={1} dur={d} delay={CAP} lines={[{ text: "꽂으면 안전 구역이 됩니다" }]} />
      </>
    ),
  },
  {
    id: "1b",
    sec: 1,
    frames: 210,
    el: (d) => (
      <>
        <Media clip="clips/s1b.mp4" dur={d} zoom={[1.0, 1.06]} origin="45% 40%" />
        <FloorPlan accent={sections[1].accent} alarmAt={ALARM_1B} dur={d} />
        <Caption
          sec={1}
          dur={d}
          lines={[
            {
              text: "다가오면 빛과 소리로 경고",
              parts: [
                { t: "다가오면 " },
                { t: "빛", color: "#ffd23c", big: true, blink: true },
                { t: "과 " },
                { t: "소리", color: "#ff8a3c", big: true },
                { t: "로 경고" },
              ],
            },
          ]}
        />
      </>
    ),
  },
  {
    id: "1c",
    sec: 1,
    frames: 375,
    el: (d) => (
      <>
        <Sites dur={d} sec={1} />
        <Caption sec={1} dur={d} lines={[{ text: "어느 작업 현장이든" }]} />
      </>
    ),
  },
  // 2. AI 감지 (현장 작업 감시 + 설비 CCTV 감시)
  {
    id: "2a",
    sec: 2,
    frames: PAD + 180,
    el: (d) => (
      <>
        {/* 영상 안에서 카메라가 장치를 따라 올라간다. 위가 잘리지 않도록 확대하지 않는다 */}
        <Media clip="clips/s2a_v2.mp4" dur={d} delay={WAIT} zoom={[1.0, 1.0]} />
      </>
    ),
  },
  {
    id: "2b",
    sec: 2,
    frames: 186,
    el: (d) => (
      <>
        <Media image="stills/s2b_cam.jpg" dur={d} zoom={[1.0, 1.06]} origin="45% 45%">
          {camBoxes.map((box, i) => (
            <DetectBox key={box.label + i} box={box} at={24 + i * 22} size={26} />
          ))}
        </Media>
        <Caption sec={2} dur={d} note="감지 표시는 연출" lines={[{ text: "작업자와 여객을 구분합니다" }]} />
      </>
    ),
  },
  {
    id: "2b2",
    sec: 2,
    frames: 180,
    el: (d) => (
      <>
        <Media image="stills/b2b.jpg" dur={d} zoom={[1.2, 1.5]} origin="22% 38%" grade="contrast(1.04) saturate(1.05)">
          {b2bBoxes.map((box, i) => (
            <DetectBox key={box.label} box={box} at={16 + i * 20} size={22} tag={i === 1 ? "right" : "top"} />
          ))}
        </Media>
        <Caption sec={2} dur={d} note="실제 현장 사진 · 실제 추론 결과" lines={[{ text: "실제 현장에서도 그대로" }]} />
      </>
    ),
  },
  {
    id: "2c",
    sec: 2,
    frames: 960,
    el: (d) => (
      <>
        <DetectScenes dur={d} sec={2} />
        <Caption
          sec={2}
          dur={d}
          note="감지 박스는 후보 모델 추론 결과 · '안전모 미착용' '구역 침범' 이름표는 연출"
          lines={[{ text: "무엇이 위험한지 알아봅니다" }]}
        />
      </>
    ),
  },
  {
    id: "2d",
    sec: 2,
    frames: 186,
    el: (d) => (
      <>
        {/* s2c_red: 쓰러짐 순간부터 라바콘 4개 LED가 빨간불로 깜빡인다 (tools/cone_alarm.py) */}
        <Media clip="clips/s2c_red.mp4" dur={d} zoom={[1.0, 1.04]} origin="40% 65%">
          <DetectBox box={fallBox} at={FALL_2D} pulse size={34} />
        </Media>
        <AlarmFrame at={FALL_2D} />
        <Badge text="쓰러짐 감지" at={FALL_2D + 2} />
        <Caption sec={2} dur={d} lines={[{ text: "쓰러짐도 놓치지 않습니다" }]} />
      </>
    ),
  },
  {
    id: "2e",
    sec: 2,
    frames: 186,
    el: (d) => (
      <>
        <Media clip="clips/s4a.mp4" dur={d} zoom={[1.0, 1.18]} origin="38% 46%" grade="contrast(1.08) saturate(0.85)">
          <DetectBox box={sparkBox} at={14} pulse size={30} />
        </Media>
        <CctvFrame name="통신실" />
        <Caption
          sec={2}
          dur={d}
          lines={[
            {
              text: "작은 스파크와 연기가 불이 되기 전에",
              parts: [{ t: "작은 스파크와 연기가 " }, { t: "불이 되기 전에", color: "#ff8a3c" }],
            },
          ]}
        />
      </>
    ),
  },
  {
    id: "2f",
    sec: 2,
    frames: 186,
    el: (d) => (
      <>
        <Media image="stills/s2f_bar.jpg" dur={d} zoom={[1.0, 1.5]} origin="55% 64%" grade="contrast(1.06) saturate(0.9)">
          <DetectBox box={barBox} at={56} pulse size={22} />
        </Media>
        <CctvFrame name="무빙워크" />
        <Caption
          sec={2}
          dur={d}
          lines={[
            {
              text: "빠진 세이프티 바 하나도 찾아냅니다",
              parts: [{ t: "빠진 " }, { t: "세이프티 바", color: "#ffd23c" }, { t: " 하나도 찾아냅니다" }],
            },
          ]}
        />
      </>
    ),
  },
  {
    id: "2g",
    sec: 2,
    frames: 216,
    el: (d) => (
      <>
        <Stage sec={2}>
          <JamSplit />
        </Stage>
        <Caption sec={2} dur={d} lines={[{ text: "끼임 사고도 바로 알립니다" }]} />
      </>
    ),
  },
  // 3. 통합 관제
  {
    id: "3a",
    sec: 3,
    frames: PAD + 176,
    el: (d) => (
      <>
        <Media clip="clips/s3a.mp4" dur={d} delay={WAIT} zoom={[1.0, 1.08]} origin="60% 30%" />
        <Caption sec={3} dur={d} delay={CAP} lines={[{ text: "실시간으로 관리자에게 알립니다" }]} />
      </>
    ),
  },
  {
    id: "3b",
    sec: 3,
    frames: 210,
    el: (d) => (
      <>
        <Stage sec={3}>
          <DashboardMock />
        </Stage>
        <Caption sec={3} dur={d} note="화면 예시" lines={[{ text: "어디서, 무엇이 일어났는지" }]} />
      </>
    ),
  },
  {
    id: "3c",
    sec: 3,
    frames: 216,
    el: (d) => (
      <>
        <Stage sec={3}>
          <SearchMock />
        </Stage>
        <Caption sec={3} dur={d} note="화면 예시" lines={[{ text: "프롬프트로 찾고, 원본으로 확인" }]} />
      </>
    ),
  },
  {
    id: "3d1",
    sec: 3,
    frames: 165,
    el: (d) => (
      <>
        <Media clip="clips/x_cone.mp4" dur={d} delay={8} zoom={[1.0, 1.0]} grade="none" />
        <Caption
          sec={3}
          dur={d}
          lines={[{ text: "AIoT 장비 라이다로 접근을 감지합니다", parts: [{ t: "AIoT 장비", color: sections[1].accent, big: true }, { t: "  라이다로 접근을 감지합니다" }] }]}
        />
      </>
    ),
  },
  {
    id: "3d2",
    sec: 3,
    frames: 165,
    el: (d) => (
      <>
        <Media clip="clips/x_cam.mp4" dur={d} delay={8} zoom={[1.0, 1.0]} grade="none" />
        <Caption
          sec={3}
          dur={d}
          lines={[{ text: "AI 카메라 AI로 위험을 판단합니다", parts: [{ t: "AI 카메라", color: sections[2].accent, big: true }, { t: "  AI로 위험을 판단합니다" }] }]}
        />
      </>
    ),
  },
  {
    id: "3d3",
    sec: 3,
    frames: 165,
    el: (d) => (
      <>
        <Media clip="clips/x_light.mp4" dur={d} delay={8} zoom={[1.3, 1.3]} origin="50% 60%" grade="none" />
        <Caption
          sec={3}
          dur={d}
          lines={[{ text: "경광등 빛과 소리로 알립니다", parts: [{ t: "경광등", color: sections[3].accent, big: true }, { t: "  빛과 소리로 알립니다" }] }]}
        />
      </>
    ),
  },
  {
    id: "3e",
    sec: 3,
    frames: 170,
    el: (d) => (
      <>
        <Media clip="clips/s3c.mp4" dur={d} from={15} zoom={[1.0, 1.04]} origin="50% 40%" />
        <TeamChips at={40} />
        <Caption
          sec={3}
          dur={d}
          lines={[{ text: "우리는 원팀입니다", parts: [{ t: "우리는 " }, { t: "원팀", color: AMBER, big: true }, { t: "입니다" }] }]}
        />
      </>
    ),
  },
  // 4. 자가 학습
  {
    id: "4a",
    sec: 4,
    frames: PAD + 236,
    el: (d) => (
      <>
        <Stage sec={4}>
          <Flow accent={sections[4].accent} delay={WAIT} />
        </Stage>
        <Caption sec={4} dur={d} delay={CAP} lines={[{ text: "오탐을 모아 다시 학습" }]} />
      </>
    ),
  },
  {
    id: "4b",
    sec: 4,
    frames: 180,
    el: (d) => (
      <>
        <Stage sec={4}>
          <Count accent={sections[4].accent} />
        </Stage>
        <Caption sec={4} dur={d} lines={[{ text: "안전조끼 오탐, 55건에서 0건으로" }]} />
      </>
    ),
  },
  {
    id: "4c",
    sec: 4,
    frames: 210,
    el: (d) => (
      <>
        <Stage sec={4}>
          <Bar accent={sections[4].accent} />
        </Stage>
        <Caption
          sec={4}
          dur={d}
          lines={[
            { text: "더 정확하게, 67.1%에서 92.6%로", to: 112 },
            { text: "사진은 밖으로 나가지 않습니다", from: 114 },
          ]}
        />
      </>
    ),
  },
  // 5. 끝: 시스템 이름 → 검은 바탕 흰 CI → 느린 페이드와 검은 화면
  { id: "5a", sec: 5, frames: 190, light: true, el: (d) => <EndCard dur={d} /> },
  { id: "5b", sec: 5, frames: 210, light: true, el: () => <LogoCard /> },
];

// 컷마다 시작 프레임을 미리 구한다
const starts: number[] = [];
cuts.reduce((sum, c) => {
  starts.push(sum);
  return sum + c.frames;
}, 0);
export const totalFrames = cuts.reduce((sum, c) => sum + c.frames, 0);
const secRange = (sec: number) => {
  const idx = cuts.map((c, i) => (c.sec === sec ? i : -1)).filter((i) => i >= 0);
  const from = starts[idx[0]];
  const last = idx[idx.length - 1];
  return { from, to: starts[last] + cuts[last].frames };
};

export const Booth: React.FC = () => {
  const frame = useCurrentFrame();
  let now = 0;
  starts.forEach((s, i) => {
    if (frame >= s) now = i;
  });
  const cut = cuts[now];
  const range = secRange(cut.sec);
  const progress = (frame - range.from) / (range.to - range.from);
  // 끝은 1.5초 동안 어두워지고 1.5초 검은 화면으로 남는다(반복 재생 이음새)
  const veil = interpolate(frame, [0, 18, totalFrames - 92, totalFrames - 46], [1, 0, 0, 1], clamp);
  return (
    <AbsoluteFill style={{ backgroundColor: "black", fontFamily: FONT }}>
      <Series>
        {cuts.map((c) => (
          <Series.Sequence key={c.id} durationInFrames={c.frames}>
            {c.el(c.frames)}
          </Series.Sequence>
        ))}
      </Series>
      {cut.light ? null : <Chrome sec={cut.sec} progress={progress} />}
      {[1, 2, 3, 4].map((sec) => (
        <Sequence key={sec} from={secRange(sec).from - INTRO_IN} durationInFrames={INTRO_TOTAL}>
          <ChapterIntro sec={sec} />
        </Sequence>
      ))}
      <AbsoluteFill style={{ backgroundColor: "black", opacity: veil }} />
    </AbsoluteFill>
  );
};
