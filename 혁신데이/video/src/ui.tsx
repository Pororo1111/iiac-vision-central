// 화면 공통 부품: 영상·사진 바탕, 자막, 감지 박스, 고정 틀, 블록 여는 화면
import {
  AbsoluteFill,
  Easing,
  Img,
  interpolate,
  spring,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import { DEEP, FONT, NAVY, RED, SYSTEM_NAME, sections } from "./scenes";
import type { BoxDef } from "./scenes";

export const clamp = { extrapolateLeft: "clamp", extrapolateRight: "clamp" } as const;
const ease = Easing.bezier(0.16, 1, 0.3, 1);

// 바탕이 되는 영상이나 사진. 천천히 확대하고, 안에 넣은 박스는 함께 움직인다.
export const Media: React.FC<{
  clip?: string;
  image?: string;
  dur: number;
  from?: number; // 영상에서 건너뛸 프레임(30fps 기준)
  rate?: number;
  len?: number; // 영상 길이(30fps 프레임). 넘어가면 마지막 장면에서 멈춘다
  delay?: number; // 블록 여는 화면에 가려지는 동안 기다리는 프레임
  zoom?: [number, number];
  origin?: string;
  grade?: string;
  children?: React.ReactNode;
}> = ({ clip, image, dur, from = 0, rate = 1, len = 151, delay = 0, zoom = [1.02, 1.07], origin = "50% 50%", grade, children }) => {
  const frame = useCurrentFrame();
  const scale = interpolate(frame, [delay, dur], zoom, clamp);
  return (
    <AbsoluteFill style={{ backgroundColor: DEEP }}>
      <AbsoluteFill style={{ transform: `scale(${scale})`, transformOrigin: origin }}>
        <AbsoluteFill style={{ filter: grade ?? "contrast(1.06) saturate(1.1)" }}>
          {clip ? (
            <Img
              src={staticFile(
                `seq/${clip.replace("clips/", "").replace(".mp4", "")}/${String(
                  Math.max(0, Math.min(len - 1, Math.round(from + Math.max(0, frame - delay) * rate))),
                ).padStart(3, "0")}.jpg`,
              )}
              style={{ width: "100%", height: "100%", objectFit: "cover" }}
            />
          ) : image ? (
            <Img src={staticFile(image)} style={{ width: "100%", height: "100%", objectFit: "cover" }} />
          ) : null}
        </AbsoluteFill>
        {children}
      </AbsoluteFill>
      {/* 가장자리를 살짝 어둡게, 아래는 자막이 읽히도록 더 어둡게 */}
      <AbsoluteFill
        style={{
          background:
            "radial-gradient(ellipse at 50% 45%, rgba(3,12,26,0) 60%, rgba(3,12,26,0.25) 100%)",
        }}
      />
      <AbsoluteFill
        style={{
          background:
            "linear-gradient(to top, rgba(3,12,26,0.6) 0%, rgba(3,12,26,0.3) 20%, rgba(3,12,26,0) 40%), linear-gradient(to bottom, rgba(3,12,26,0.7) 0%, rgba(3,12,26,0) 17%)",
        }}
      />
    </AbsoluteFill>
  );
};

// 아래 자막. 줄마다 아래에서 밀려 올라온다.
export type Part = { t: string; color?: string; big?: boolean; blink?: boolean };
export type Line = { text: string; from?: number; to?: number; parts?: Part[] };
export const Caption: React.FC<{ sec: number; lines: Line[]; dur: number; delay?: number; note?: string }> = ({
  sec,
  lines,
  dur,
  delay = 0,
  note,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const s = sections[sec];
  const kick = spring({ frame: frame - delay - 2, fps, config: { damping: 200 } });
  return (
    <div style={{ position: "absolute", left: 84, right: 84, bottom: 132, fontFamily: FONT, color: "white" }}>
      <div style={{ display: "flex", alignItems: "center", gap: 18, opacity: kick, marginBottom: 14 }}>
        <div style={{ width: interpolate(kick, [0, 1], [0, 56]), height: 6, borderRadius: 3, background: s.accent }} />
        <div style={{ fontSize: 34, fontWeight: 700, letterSpacing: 1, color: s.accent }}>
          {s.no ? `${s.no}  ${s.label}` : s.label}
        </div>
        {note ? (
          <div
            style={{
              fontSize: 24,
              fontWeight: 600,
              padding: "4px 14px",
              borderRadius: 999,
              border: "2px solid rgba(255,255,255,0.45)",
              color: "rgba(255,255,255,0.8)",
            }}
          >
            {note}
          </div>
        ) : null}
      </div>
      <div style={{ position: "relative", height: 108 }}>
        {lines.map((line) => {
          const start = (line.from ?? 0) + delay;
          const end = line.to ?? dur;
          const enter = interpolate(frame, [start + 4, start + 22], [0, 1], { ...clamp, easing: ease });
          const exit = interpolate(frame, [end - 8, end], [1, 0], clamp);
          if (frame < start || frame > end) return null;
          return (
            <div key={line.text} style={{ position: "absolute", left: 0, top: 0, overflow: "hidden", height: 108 }}>
              <div
                style={{
                  fontSize: 84,
                  fontWeight: 800,
                  lineHeight: "108px",
                  letterSpacing: -1.5,
                  whiteSpace: "nowrap",
                  transform: `translateY(${(1 - enter) * 110}px)`,
                  opacity: exit,
                  textShadow: "0 2px 6px rgba(0,0,0,0.8), 0 4px 30px rgba(0,0,0,0.6)",
                }}
              >
                {line.parts
                  ? line.parts.map((p, pi) => (
                      <span
                        key={pi}
                        style={{
                          color: p.color,
                          fontSize: p.big ? 104 : undefined,
                          fontWeight: p.big ? 900 : undefined,
                          opacity: p.blink ? 0.55 + 0.45 * Math.abs(Math.sin((frame - start) / 7)) : undefined,
                          textShadow: p.color ? `0 2px 6px rgba(0,0,0,0.8), 0 0 26px ${p.color}88` : undefined,
                        }}
                      >
                        {p.t}
                      </span>
                    ))
                  : line.text}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
};

// 감지 박스: 네 귀퉁이 꺾쇠 + 이름표. 바탕과 같은 좌표계(비율)를 쓴다.
export const DetectBox: React.FC<{ box: BoxDef; at?: number; pulse?: boolean; tag?: "top" | "right"; size?: number }> = ({
  box,
  at = 0,
  pulse = false,
  tag = "top",
  size = 30,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const show = spring({ frame: frame - at, fps, config: { damping: 18, stiffness: 160 } });
  if (frame < at) return null;
  const glow = pulse ? 0.55 + 0.45 * Math.sin((frame - at) / 3) : 1;
  const c = box.color;
  const corner = (pos: React.CSSProperties): React.CSSProperties => ({
    position: "absolute",
    width: "28%",
    height: "28%",
    minWidth: 14,
    minHeight: 14,
    maxWidth: 46,
    maxHeight: 46,
    ...pos,
  });
  const t = 5;
  return (
    <div
      style={{
        position: "absolute",
        left: `${box.x * 100}%`,
        top: `${box.y * 100}%`,
        width: `${box.w * 100}%`,
        height: `${box.h * 100}%`,
        opacity: Math.min(1, show * 1.4),
        transform: `scale(${interpolate(show, [0, 1], [1.5, 1])})`,
      }}
    >
      <div
        style={{
          position: "absolute",
          inset: 0,
          border: `2px solid ${c}`,
          background: `${c}1f`,
          boxShadow: `0 0 ${26 * glow}px ${c}`,
          opacity: 0.55 + 0.45 * glow,
        }}
      />
      <div style={corner({ left: -t, top: -t, borderLeft: `${t}px solid ${c}`, borderTop: `${t}px solid ${c}` })} />
      <div style={corner({ right: -t, top: -t, borderRight: `${t}px solid ${c}`, borderTop: `${t}px solid ${c}` })} />
      <div style={corner({ left: -t, bottom: -t, borderLeft: `${t}px solid ${c}`, borderBottom: `${t}px solid ${c}` })} />
      <div style={corner({ right: -t, bottom: -t, borderRight: `${t}px solid ${c}`, borderBottom: `${t}px solid ${c}` })} />
      <div
        style={{
          position: "absolute",
          ...(tag === "top" ? { left: -t, bottom: "100%", marginBottom: 10 } : { left: "100%", top: -t, marginLeft: 10 }),
          whiteSpace: "nowrap",
          padding: "4px 14px",
          borderRadius: 6,
          background: c,
          color: "#04101f",
          font: `800 ${size}px ${FONT}`,
        }}
      >
        {box.label}
      </div>
    </div>
  );
};

// 유리판 느낌의 정보 칸
export const glass: React.CSSProperties = {
  background: "rgba(6,23,48,0.72)",
  border: "1.5px solid rgba(255,255,255,0.18)",
  borderRadius: 22,
  boxShadow: "0 20px 60px rgba(0,0,0,0.35)",
  fontFamily: FONT,
  color: "white",
};

// 오른쪽 위에 뜨는 알림 띠
export const Badge: React.FC<{ text: string; at?: number; color?: string; blink?: boolean }> = ({
  text,
  at = 0,
  color = RED,
  blink = true,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const show = spring({ frame: frame - at, fps, config: { damping: 16, stiffness: 170 } });
  if (frame < at) return null;
  const dot = blink ? 0.4 + 0.6 * Math.abs(Math.sin((frame - at) / 5)) : 1;
  return (
    <div
      style={{
        position: "absolute",
        right: 84,
        top: 136,
        display: "flex",
        alignItems: "center",
        gap: 18,
        padding: "16px 34px 16px 28px",
        borderRadius: 18,
        background: color,
        color: "white",
        font: `800 56px ${FONT}`,
        boxShadow: `0 0 70px ${color}99`,
        transform: `translateX(${(1 - show) * 80}px) scale(${interpolate(show, [0, 1], [1.12, 1])})`,
        opacity: Math.min(1, show * 1.5),
      }}
    >
      <div style={{ width: 22, height: 22, borderRadius: 11, background: "white", opacity: dot }} />
      {text}
    </div>
  );
};

// 화면 테두리가 빨갛게 숨 쉰다
export const AlarmFrame: React.FC<{ at?: number; color?: string }> = ({ at = 0, color = RED }) => {
  const frame = useCurrentFrame();
  if (frame < at) return null;
  const k = 0.45 + 0.55 * Math.abs(Math.sin((frame - at) / 6));
  return (
    <AbsoluteFill
      style={{ boxShadow: `inset 0 0 0 10px ${color}, inset 0 0 160px 30px ${color}88`, opacity: k }}
    />
  );
};

// CCTV 화면 장식: 꺾쇠, 카메라 이름, LIVE 표시, 가는 주사선
export const CctvFrame: React.FC<{ name: string }> = ({ name }) => {
  const frame = useCurrentFrame();
  const dot = frame % 30 < 18 ? 1 : 0.25;
  const m = 56;
  const arm = 70;
  const line = "4px solid rgba(255,255,255,0.75)";
  const corner = (pos: React.CSSProperties): React.CSSProperties => ({ position: "absolute", width: arm, height: arm, ...pos });
  return (
    <AbsoluteFill>
      <AbsoluteFill
        style={{
          background: "repeating-linear-gradient(to bottom, rgba(255,255,255,0.035) 0px, rgba(255,255,255,0.035) 2px, transparent 2px, transparent 6px)",
        }}
      />
      <div style={corner({ left: m, top: 124, borderLeft: line, borderTop: line })} />
      <div style={corner({ right: m, top: 124, borderRight: line, borderTop: line })} />
      <div
        style={{
          position: "absolute",
          left: m + 28,
          top: 146,
          display: "flex",
          alignItems: "center",
          gap: 14,
          font: `700 32px ${FONT}`,
          color: "white",
          textShadow: "0 2px 10px rgba(0,0,0,0.7)",
        }}
      >
        <div style={{ width: 18, height: 18, borderRadius: 9, background: RED, opacity: dot }} />
        <span style={{ letterSpacing: 2 }}>LIVE</span>
        <span style={{ opacity: 0.6 }}>|</span>
        <span>{name}</span>
      </div>
    </AbsoluteFill>
  );
};

// 위·아래 고정 틀. sec: 지금 블록, progress: 그 블록 안에서 0~1
export const Chrome: React.FC<{ sec: number; progress: number }> = ({ sec, progress }) => {
  const bars = sections.slice(1, 5);
  return (
    <AbsoluteFill style={{ fontFamily: FONT, color: "white" }}>
      <div
        style={{
          position: "absolute",
          left: 84,
          right: 84,
          top: 44,
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          textShadow: "0 2px 16px rgba(0,0,0,0.5)",
        }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: 18 }}>
          <Mark size={44} />
          <div style={{ fontSize: 40, fontWeight: 800, letterSpacing: -0.5 }}>{SYSTEM_NAME}</div>
        </div>
<Img src={staticFile("stills/logo_white.png")} style={{ height: 46, opacity: 0.95 }} />
      </div>
      <div style={{ position: "absolute", left: 84, right: 84, bottom: 44, display: "flex", gap: 18 }}>
        {bars.map((b, i) => {
          const n = i + 1;
          const active = n === sec;
          const fill = n < sec ? 1 : active ? progress : 0;
          return (
            <div key={b.no} style={{ flex: 1 }}>
              <div
                style={{
                  fontSize: 27,
                  fontWeight: active ? 800 : 600,
                  color: active ? "white" : "rgba(255,255,255,0.5)",
                  marginBottom: 10,
                  display: "flex",
                  gap: 10,
                }}
              >
                <span style={{ color: active ? b.accent : undefined }}>{b.no}</span>
                {b.label}
              </div>
              <div style={{ height: 6, borderRadius: 3, background: "rgba(255,255,255,0.22)", overflow: "hidden" }}>
                <div style={{ height: 6, borderRadius: 3, width: `${fill * 100}%`, background: b.accent }} />
              </div>
            </div>
          );
        })}
      </div>
    </AbsoluteFill>
  );
};

// 작은 표식: 라바콘 모양
export const Mark: React.FC<{ size: number; dark?: boolean }> = ({ size, dark }) => (
  <svg width={size} height={size} viewBox="0 0 48 48">
    <rect x={1.5} y={1.5} width={45} height={45} rx={12} fill={dark ? NAVY : "rgba(255,255,255,0.14)"} stroke={dark ? NAVY : "rgba(255,255,255,0.55)"} strokeWidth={2} />
    <path d="M24 9 L33 35 H15 Z" fill="#ff8a2a" />
    <path d="M20.2 20 H27.8 L29.6 25.2 H18.4 Z" fill="white" />
    <rect x={11} y={35} width={26} height={4.5} rx={2} fill="#ff8a2a" />
    <circle cx={24} cy={9} r={3.4} fill="#2fd67b" />
  </svg>
);

// 블록 여는 화면. 옆에서 밀고 들어와 번호와 제목을 보여 주고 다시 밀려 나간다.
export const INTRO_IN = 16;
export const INTRO_HOLD = 74;
export const INTRO_OUT = 22;
export const INTRO_TOTAL = INTRO_IN + INTRO_HOLD + INTRO_OUT;
export const ChapterIntro: React.FC<{ sec: number }> = ({ sec }) => {
  const frame = useCurrentFrame();
  const s = sections[sec];
  const cover = interpolate(frame, [0, INTRO_IN], [100, 0], { ...clamp, easing: Easing.out(Easing.cubic) });
  const leave = interpolate(frame, [INTRO_IN + INTRO_HOLD, INTRO_TOTAL], [0, 100], {
    ...clamp,
    easing: Easing.inOut(Easing.cubic),
  });
  const t = frame - INTRO_IN;
  const rise = (d: number) => interpolate(t, [d, d + 18], [0, 1], { ...clamp, easing: ease });
  const out = interpolate(frame, [INTRO_IN + INTRO_HOLD - 4, INTRO_IN + INTRO_HOLD + 6], [1, 0], clamp);
  const cover2 = interpolate(frame, [3, INTRO_IN + 6], [100, 0], { ...clamp, easing: Easing.out(Easing.cubic) });
  return (
    <AbsoluteFill style={{ clipPath: `inset(0 ${cover}% 0 ${leave}%)` }}>
      <AbsoluteFill style={{ background: s.accent }} />
      <AbsoluteFill
        style={{
          background: `radial-gradient(circle at 78% 30%, #0e3a6e 0%, ${NAVY} 45%, ${DEEP} 100%)`,
          clipPath: `inset(0 ${cover2}% 0 ${Math.min(100, leave * 1.3)}%)`,
        }}
      >
        <AbsoluteFill
          style={{
            backgroundImage:
              "linear-gradient(rgba(255,255,255,0.045) 1px, transparent 1px), linear-gradient(90deg, rgba(255,255,255,0.045) 1px, transparent 1px)",
            backgroundSize: "96px 96px",
          }}
        />
        <div
          style={{
            position: "absolute",
            right: 60,
            top: 40,
            font: `900 760px ${FONT}`,
            lineHeight: 1,
            color: "transparent",
            WebkitTextStroke: `3px ${s.accent}55`,
            letterSpacing: -30,
            transform: `translateX(${(1 - rise(0)) * 120}px)`,
            opacity: rise(0) * out,
          }}
        >
          {s.no}
        </div>
        <div style={{ position: "absolute", left: 150, top: 370, fontFamily: FONT, color: "white", opacity: out }}>
          <div style={{ display: "flex", alignItems: "center", gap: 24, opacity: rise(2) }}>
            <div style={{ width: interpolate(rise(2), [0, 1], [0, 110]), height: 10, borderRadius: 5, background: s.accent }} />
            <div style={{ fontSize: 60, fontWeight: 800, color: s.accent, letterSpacing: 2 }}>
              {s.no} {s.label}
            </div>
          </div>
          <div style={{ overflow: "hidden", marginTop: 26, height: 190 }}>
            <div
              style={{
                fontSize: 138,
                fontWeight: 800,
                letterSpacing: -4,
                lineHeight: "190px",
                whiteSpace: "nowrap",
                transform: `translateY(${(1 - rise(6)) * 200}px)`,
              }}
            >
              {s.title}
            </div>
          </div>
        </div>
      </AbsoluteFill>
    </AbsoluteFill>
  );
};
