// Remotion으로 그리는 그래픽: 숫자 장면, 평면도, 화면 예시(관제 알림, 영상 검색), 끝 화면
import { AbsoluteFill, Easing, Img, interpolate, spring, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { AMBER, DEEP, FONT, GREEN, NAVY, RED, SYSTEM_NAME, jamBoxes, sections } from "./scenes";
import { DetectBox, clamp, glass } from "./ui";

const ease = Easing.bezier(0.16, 1, 0.3, 1);

// 그래픽 장면의 바탕: 짙은 남색 + 가는 격자 + 흐린 큰 번호
export const Stage: React.FC<{ sec: number; children?: React.ReactNode }> = ({ sec, children }) => {
  const frame = useCurrentFrame();
  const s = sections[sec];
  return (
    <AbsoluteFill style={{ background: `radial-gradient(circle at 75% 20%, #0f3a6c 0%, ${NAVY} 48%, ${DEEP} 100%)` }}>
      <AbsoluteFill
        style={{
          backgroundImage:
            "linear-gradient(rgba(255,255,255,0.04) 1px, transparent 1px), linear-gradient(90deg, rgba(255,255,255,0.04) 1px, transparent 1px)",
          backgroundSize: "96px 96px",
          backgroundPosition: `${-frame * 0.25}px 0`,
        }}
      />
      <div
        style={{
          position: "absolute",
          right: 40,
          bottom: 60,
          font: `900 620px ${FONT}`,
          lineHeight: 1,
          letterSpacing: -24,
          color: "transparent",
          WebkitTextStroke: `2px ${s.accent}2e`,
        }}
      >
        {s.no}
      </div>
      {children}
      <AbsoluteFill
        style={{ background: "linear-gradient(to top, rgba(3,12,26,0.85) 0%, rgba(3,12,26,0) 34%)" }}
      />
    </AbsoluteFill>
  );
};

// 그래픽이 쓰는 영역: 위 틀 아래부터 자막 위까지
const AREA: React.CSSProperties = {
  position: "absolute",
  left: 84,
  right: 84,
  top: 150,
  height: 600,
  fontFamily: FONT,
  color: "white",
};

// 5a 자가 학습 흐름. 숫자는 성과 포스터 값이다.
const FLOW = [
  { big: "413", unit: "장", small: "현장 사진" },
  { big: "373", unit: "개", small: "잘못 잡은 상자" },
  { big: "388", unit: "장", small: "학습 사진" },
  { big: "50", unit: "회", small: "다시 학습" },
  { big: "적용", unit: "", small: "현장 장비" },
];

export const Flow: React.FC<{ accent: string; delay?: number }> = ({ accent, delay = 0 }) => {
  const frame = useCurrentFrame() - delay;
  const { fps } = useVideoConfig();
  const line = interpolate(frame, [6, 112], [0, 100], { ...clamp, easing: Easing.inOut(Easing.cubic) });
  return (
    <div style={{ ...AREA, display: "flex", alignItems: "center" }}>
      <div style={{ position: "absolute", left: 40, right: 40, top: "50%", height: 4, background: "rgba(255,255,255,0.12)" }}>
        <div style={{ width: `${line}%`, height: 4, background: accent, boxShadow: `0 0 18px ${accent}` }} />
      </div>
      <div style={{ display: "flex", gap: 30, width: "100%" }}>
        {FLOW.map((step, i) => {
          const show = spring({ frame: frame - 6 - i * 22, fps, config: { damping: 18, stiffness: 140 } });
          const last = i === FLOW.length - 1;
          return (
            <div
              key={step.small}
              style={{
                ...glass,
                flex: 1,
                height: 330,
                display: "flex",
                flexDirection: "column",
                alignItems: "center",
                justifyContent: "center",
                background: last ? accent : "rgba(9,30,60,0.92)",
                border: `2px solid ${last ? accent : "rgba(255,255,255,0.22)"}`,
                color: last ? "#04101f" : "white",
                opacity: Math.min(1, show * 1.3),
                transform: `translateY(${(1 - show) * 60}px) scale(${interpolate(show, [0, 1], [0.92, 1])})`,
              }}
            >
              <div style={{ fontSize: 30, fontWeight: 800, opacity: 0.6, marginBottom: 6 }}>STEP {i + 1}</div>
              <div style={{ fontSize: 118, fontWeight: 800, letterSpacing: -3, lineHeight: 1.1 }}>
                {step.big}
                <span style={{ fontSize: 56, marginLeft: 4 }}>{step.unit}</span>
              </div>
              <div style={{ fontSize: 42, fontWeight: 600, marginTop: 10 }}>{step.small}</div>
            </div>
          );
        })}
      </div>
    </div>
  );
};

// 5b 오탐 55건 → 0건
export const Count: React.FC<{ accent: string }> = ({ accent }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const value = Math.round(interpolate(frame, [28, 88], [55, 0], { ...clamp, easing: Easing.out(Easing.quad) }));
  const done = value === 0;
  const pop = spring({ frame: frame - 88, fps, config: { damping: 9, stiffness: 180 } });
  const enter = interpolate(frame, [0, 16], [0, 1], { ...clamp, easing: ease });
  return (
    <div style={{ ...AREA, display: "flex", alignItems: "center", justifyContent: "center", gap: 90, opacity: enter }}>
      <div style={{ textAlign: "center", opacity: 0.55 }}>
        <div style={{ fontSize: 46, fontWeight: 600 }}>다시 배우기 전</div>
        <div style={{ fontSize: 230, fontWeight: 800, lineHeight: 1.05, letterSpacing: -8 }}>
          55<span style={{ fontSize: 110 }}>건</span>
        </div>
      </div>
      <svg width={170} height={90} viewBox="0 0 170 90">
        <path d="M6 45 H150 M112 10 L152 45 L112 80" fill="none" stroke={accent} strokeWidth={14} strokeLinecap="round" strokeLinejoin="round" />
      </svg>
      <div style={{ textAlign: "center" }}>
        <div style={{ fontSize: 46, fontWeight: 600, color: accent }}>다시 배운 뒤</div>
        <div
          style={{
            fontSize: 460,
            fontWeight: 800,
            lineHeight: 1,
            letterSpacing: -16,
            color: done ? accent : "white",
            textShadow: done ? `0 0 90px ${accent}88` : "none",
            transform: `scale(${done ? interpolate(pop, [0, 1], [1.25, 1]) : 1})`,
          }}
        >
          {value}
          <span style={{ fontSize: 200, letterSpacing: 0 }}>건</span>
        </div>
      </div>
    </div>
  );
};

// 5c 정탐률 67.1% → 92.6%
export const Bar: React.FC<{ accent: string }> = ({ accent }) => {
  const frame = useCurrentFrame();
  const grow = interpolate(frame, [6, 30], [0, 1], { ...clamp, easing: ease });
  const value = interpolate(frame, [30, 92], [67.1, 92.6], { ...clamp, easing: Easing.inOut(Easing.cubic) });
  const row = (label: string, percent: number, color: string, big: boolean) => (
    <div style={{ display: "flex", alignItems: "center", gap: 36, marginBottom: big ? 0 : 44 }}>
      <div style={{ width: 170, fontSize: 50, fontWeight: 700, color: big ? "white" : "rgba(255,255,255,0.6)" }}>{label}</div>
      <div style={{ flex: 1, height: big ? 130 : 76, borderRadius: 14, background: "rgba(255,255,255,0.1)", overflow: "hidden" }}>
        <div
          style={{
            width: `${percent * grow}%`,
            height: "100%",
            borderRadius: 14,
            background: big ? `linear-gradient(90deg, ${color}aa, ${color})` : color,
            boxShadow: big ? `0 0 40px ${color}77` : "none",
          }}
        />
      </div>
      <div
        style={{
          width: 500,
          fontSize: big ? 170 : 90,
          fontWeight: 800,
          letterSpacing: big ? -6 : -2,
          textAlign: "right",
          color: big ? color : "rgba(255,255,255,0.6)",
          fontVariantNumeric: "tabular-nums",
        }}
      >
        {percent.toFixed(1)}
        <span style={{ fontSize: big ? 90 : 54 }}>%</span>
      </div>
    </div>
  );
  return (
    <div style={{ ...AREA, display: "flex", flexDirection: "column", justifyContent: "center" }}>
      <div style={{ fontSize: 44, fontWeight: 700, color: "rgba(255,255,255,0.75)", marginBottom: 34 }}>
        정탐률 <span style={{ fontWeight: 500, opacity: 0.7 }}>(맞게 잡은 비율)</span>
      </div>
      {row("이전", 67.1, "rgba(255,255,255,0.4)", false)}
      {row("지금", value, accent, true)}
    </div>
  );
};

// 1b 구석 평면도. 거리 값은 연출용 예시다(실제 경보 거리 설정값이 아니다).
export const FloorPlan: React.FC<{ accent: string; alarmAt: number; dur: number }> = ({ accent, alarmAt, dur }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const enter = spring({ frame: frame - 6, fps, config: { damping: 200 } });
  const distance = interpolate(frame, [0, alarmAt, dur], [9.5, 6.0, 5.4], clamp);
  const alarm = frame >= alarmAt;
  const color = alarm ? RED : accent;
  const blink = alarm ? 0.55 + 0.45 * Math.sin((frame - alarmAt) / 2.5) : 1;
  const cones = [
    [120, 250],
    [250, 250],
    [120, 120],
    [250, 120],
  ];
  const py = 120 - distance * 11 + 30;
  const pulse = (frame % 40) / 40;
  return (
    <div
      style={{
        ...glass,
        position: "absolute",
        right: 84,
        top: 136,
        width: 430,
        padding: "22px 26px 20px",
        border: `2.5px solid ${color}`,
        opacity: enter,
        transform: `translateX(${(1 - enter) * 60}px)`,
      }}
    >
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 6 }}>
        <div style={{ fontSize: 30, fontWeight: 700, opacity: 0.85 }}>라이다 감지</div>
        <div
          style={{
            fontSize: 28,
            fontWeight: 800,
            padding: "3px 16px",
            borderRadius: 999,
            background: color,
            color: "#04101f",
            opacity: blink,
          }}
        >
          {alarm ? "접근 경고" : "안전"}
        </div>
      </div>
      <svg width={378} height={290} viewBox="0 0 378 300">
        <rect x={120} y={120} width={130} height={130} fill="rgba(255,255,255,0.07)" stroke="rgba(255,255,255,0.45)" strokeWidth={2.5} strokeDasharray="9 8" />
        <rect x={160} y={160} width={50} height={50} rx={6} fill="rgba(255,255,255,0.28)" />
        {cones.map(([x, y], i) => {
          const hot = alarm && i >= 2;
          return (
            <g key={`${x}-${y}`}>
              <circle cx={x} cy={y} r={22 + pulse * 46} fill="none" stroke={hot ? RED : accent} strokeWidth={2.5} opacity={(1 - pulse) * 0.9} />
              <circle cx={x} cy={y} r={13} fill={hot ? RED : "#ff8a2a"} opacity={hot ? blink : 1} />
            </g>
          );
        })}
        <line x1={205} y1={py + 14} x2={235} y2={108} stroke={color} strokeWidth={3.5} strokeDasharray="6 6" />
        <circle cx={198} cy={py} r={15} fill={alarm ? RED : AMBER} />
        <text x={222} y={py + 9} fill="white" fontSize={24} fontWeight={700} fontFamily={FONT}>
          여객
        </text>
      </svg>
      <div style={{ display: "flex", alignItems: "baseline", justifyContent: "space-between", marginTop: -6 }}>
        <div style={{ fontSize: 32, fontWeight: 600, opacity: 0.85 }}>여객까지</div>
        <div style={{ fontSize: 80, fontWeight: 800, color, letterSpacing: -2, fontVariantNumeric: "tabular-nums" }}>
          {distance.toFixed(1)}
          <span style={{ fontSize: 46 }}>m</span>
        </div>
      </div>
    </div>
  );
};

// 3c 감지 → 판단 → 알림
export const TeamChips: React.FC<{ at: number }> = ({ at }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const items = [
    { name: "AIoT 센싱", role: "감지", color: sections[1].accent },
    { name: "AI 이미징", role: "판단", color: sections[2].accent },
    { name: "관제", role: "알림", color: sections[3].accent },
  ];
  return (
    <div style={{ position: "absolute", right: 84, bottom: 140, display: "flex", alignItems: "center", gap: 16, fontFamily: FONT }}>
      {items.map((it, i) => {
        const show = spring({ frame: frame - at - i * 22, fps, config: { damping: 14, stiffness: 170 } });
        return (
          <div key={it.role} style={{ display: "flex", alignItems: "center", gap: 16, opacity: Math.min(1, show * 1.4) }}>
            {i > 0 ? (
              <svg width={44} height={40} viewBox="0 0 44 40">
                <path d="M4 20 H36 M24 7 L37 20 L24 33" fill="none" stroke="white" strokeWidth={6} strokeLinecap="round" strokeLinejoin="round" />
              </svg>
            ) : null}
            <div
              style={{
                ...glass,
                padding: "12px 26px 14px",
                textAlign: "center",
                border: `2.5px solid ${it.color}`,
                transform: `scale(${interpolate(show, [0, 1], [0.7, 1])})`,
              }}
            >
              <div style={{ fontSize: 26, fontWeight: 600, opacity: 0.8 }}>{it.name}</div>
              <div style={{ fontSize: 58, fontWeight: 800, color: it.color, lineHeight: 1.1 }}>{it.role}</div>
            </div>
          </div>
        );
      })}
    </div>
  );
};

// 3b 관제 화면 예시. 실제 대시보드 녹화가 준비되면 바꾼다.
export const DashboardMock: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const accent = sections[3].accent;
  const panel = interpolate(frame, [0, 18], [0, 1], { ...clamp, easing: ease });
  const card = spring({ frame: frame - 16, fps, config: { damping: 15, stiffness: 150 } });
  const ring = ((frame - 16) % 36) / 36;
  const hot = frame >= 16;
  const row = (title: string, where: string, when: string, img: string, color: string, k: number, big: boolean) => (
    <div
      style={{
        display: "flex",
        gap: 24,
        padding: 20,
        borderRadius: 18,
        background: big ? "rgba(255,75,75,0.16)" : "rgba(255,255,255,0.06)",
        border: `2.5px solid ${big ? color : "rgba(255,255,255,0.14)"}`,
        boxShadow: big ? `0 0 50px ${color}55` : "none",
        opacity: Math.min(1, k * 1.3) * (big ? 1 : 0.7),
        transform: `translateX(${(1 - k) * 120}px)`,
        marginBottom: 20,
      }}
    >
      <Img src={staticFile(img)} style={{ width: big ? 300 : 190, height: big ? 169 : 107, objectFit: "cover", borderRadius: 12 }} />
      <div style={{ flex: 1 }}>
        <div style={{ display: "flex", alignItems: "center", gap: 14 }}>
          <div style={{ width: 18, height: 18, borderRadius: 9, background: color }} />
          <div style={{ fontSize: big ? 58 : 38, fontWeight: 800 }}>{title}</div>
        </div>
        <div style={{ fontSize: big ? 34 : 28, fontWeight: 600, opacity: 0.85, marginTop: 8 }}>{where}</div>
        <div style={{ fontSize: big ? 30 : 26, fontWeight: 600, opacity: 0.6, marginTop: 4 }}>{when}</div>
      </div>
    </div>
  );
  return (
    <div style={{ ...AREA, display: "flex", gap: 30, opacity: panel, transform: `translateY(${(1 - panel) * 30}px)` }}>
      <div style={{ ...glass, flex: 1.05, padding: 28, position: "relative", overflow: "hidden" }}>
        <div style={{ fontSize: 34, fontWeight: 700, opacity: 0.85 }}>작업 구역 현황</div>
        <svg width="100%" height={500} viewBox="60 40 660 410" style={{ marginTop: 8 }}>
          <path d="M30 420 Q380 250 730 420" fill="none" stroke="rgba(255,255,255,0.16)" strokeWidth={56} strokeLinecap="round" />
          <path d="M30 420 Q380 250 730 420" fill="none" stroke="rgba(255,255,255,0.3)" strokeWidth={2} strokeDasharray="12 12" />
          <rect x={90} y={70} width={150} height={110} rx={12} fill="rgba(255,255,255,0.06)" stroke="rgba(255,255,255,0.25)" strokeWidth={2} />
          <rect x={520} y={60} width={170} height={120} rx={12} fill="rgba(255,255,255,0.06)" stroke="rgba(255,255,255,0.25)" strokeWidth={2} />
          <circle cx={165} cy={125} r={10} fill={GREEN} />
          <circle cx={605} cy={120} r={10} fill={GREEN} />
          <rect x={300} y={130} width={170} height={150} rx={10} fill={hot ? "rgba(255,75,75,0.14)" : "rgba(255,255,255,0.06)"} stroke={hot ? RED : "rgba(255,255,255,0.4)"} strokeWidth={3} strokeDasharray="10 8" />
          {[
            [300, 130],
            [470, 130],
            [300, 280],
            [470, 280],
          ].map(([x, y]) => (
            <circle key={`${x}${y}`} cx={x} cy={y} r={11} fill="#ff8a2a" />
          ))}
          {hot ? (
            <>
              <circle cx={385} cy={205} r={16 + ring * 80} fill="none" stroke={RED} strokeWidth={5} opacity={1 - ring} />
              <circle cx={385} cy={205} r={18} fill={RED} />
            </>
          ) : (
            <circle cx={385} cy={205} r={12} fill={GREEN} />
          )}
          <text x={300} y={112} fill="white" fontSize={28} fontWeight={700} fontFamily={FONT}>
            작업 구역 A
          </text>
        </svg>
      </div>
      <div style={{ ...glass, flex: 1, padding: 28 }}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 20 }}>
          <div style={{ fontSize: 34, fontWeight: 700, opacity: 0.85 }}>실시간 경보</div>
          <div style={{ fontSize: 28, fontWeight: 800, padding: "2px 18px", borderRadius: 999, background: hot ? RED : accent, color: "white" }}>
            {hot ? "새 경보 1" : "대기"}
          </div>
        </div>
        {row("쓰러짐 감지", "작업 구역 A · AI 카메라", "방금 전", "stills/snap_fall.jpg", RED, card, true)}
        {row("구역 접근 경고", "작업 구역 A · AIoT 장비", "2분 전", "stills/snap_warn.jpg", AMBER, panel, false)}
      </div>
    </div>
  );
};

// 4d 영상 검색 화면 예시. 실제 화면 녹화가 준비되면 바꾼다.
export const SearchMock: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const accent = sections[3].accent;
  const query = "작업 구역에서 쓰러진 사람";
  const typed = query.slice(0, Math.round(interpolate(frame, [14, 62], [0, query.length], clamp)));
  const caret = frame % 20 < 12 && frame < 78;
  const bar = interpolate(frame, [0, 14], [0, 1], { ...clamp, easing: ease });
  const thumbs = ["stills/snap_fall.jpg", "stills/s1c_2.jpg", "stills/snap_warn.jpg", "stills/s1c_4.jpg"];
  return (
    <div style={{ ...AREA }}>
      <div
        style={{
          ...glass,
          margin: "0 auto",
          width: 1320,
          height: 120,
          borderRadius: 60,
          display: "flex",
          alignItems: "center",
          padding: "0 44px",
          gap: 28,
          border: `3px solid ${accent}`,
          boxShadow: `0 0 60px ${accent}44`,
          opacity: bar,
          transform: `scale(${interpolate(bar, [0, 1], [0.94, 1])})`,
        }}
      >
        <svg width={54} height={54} viewBox="0 0 54 54">
          <circle cx={23} cy={23} r={16} fill="none" stroke={accent} strokeWidth={6} />
          <path d="M35 35 L48 48" stroke={accent} strokeWidth={7} strokeLinecap="round" />
        </svg>
        <div style={{ fontSize: 60, fontWeight: 700, letterSpacing: -1 }}>
          {typed}
          <span style={{ opacity: caret ? 1 : 0, color: accent, fontWeight: 400 }}>|</span>
        </div>
      </div>
      <div style={{ display: "flex", gap: 26, marginTop: 50, alignItems: "flex-start" }}>
        {thumbs.map((src, i) => {
          const show = spring({ frame: frame - 74 - i * 8, fps, config: { damping: 16, stiffness: 150 } });
          const best = i === 0;
          const lift = best ? spring({ frame: frame - 108, fps, config: { damping: 14 } }) : 0;
          return (
            <div
              key={src}
              style={{
                flex: best ? 1.45 : 1,
                opacity: Math.min(1, show * 1.3) * (best ? 1 : interpolate(lift ? 1 : 0, [0, 1], [1, 1]) * (frame > 108 ? 0.55 : 1)),
                transform: `translateY(${(1 - show) * 70}px)`,
              }}
            >
              <div
                style={{
                  position: "relative",
                  borderRadius: 18,
                  overflow: "hidden",
                  border: `4px solid ${best && frame > 104 ? accent : "rgba(255,255,255,0.2)"}`,
                  boxShadow: best && frame > 104 ? `0 0 60px ${accent}66` : "none",
                  aspectRatio: "16 / 9",
                }}
              >
                <Img src={staticFile(src)} style={{ width: "100%", height: "100%", objectFit: "cover" }} />
                {best ? (
                  <div
                    style={{
                      position: "absolute",
                      left: 16,
                      top: 16,
                      padding: "4px 18px",
                      borderRadius: 999,
                      background: accent,
                      color: "#04101f",
                      font: `800 30px ${FONT}`,
                      opacity: lift,
                    }}
                  >
                    가장 비슷한 장면
                  </div>
                ) : null}
              </div>
              {best ? (
                <div style={{ display: "flex", alignItems: "center", gap: 14, marginTop: 18, opacity: lift, fontSize: 38, fontWeight: 700 }}>
                  <svg width={40} height={40} viewBox="0 0 40 40">
                    <circle cx={20} cy={20} r={18} fill={accent} />
                    <path d="M16 12 L29 20 L16 28 Z" fill="#04101f" />
                  </svg>
                  원본 영상으로 확인
                </div>
              ) : null}
            </div>
          );
        })}
      </div>
    </div>
  );
};

// 4c 끼임 3분할
const JAMS = [
  { name: "에스컬레이터", src: "stills/s4c_esc.jpg" },
  { name: "무빙워크", src: "stills/s4c_walk.jpg" },
  { name: "엘리베이터", src: "stills/s4c_elev.jpg" },
];
export const JamSplit: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const W = 568;
  const H = 610;
  const IW = (H * 16) / 9;
  return (
    <div style={{ position: "absolute", left: 84, top: 136, display: "flex", gap: 24, fontFamily: FONT, color: "white" }}>
      {JAMS.map((jam, i) => {
        const show = spring({ frame: frame - i * 6, fps, config: { damping: 200 } });
        const at = 30 + i * 58;
        const on = frame >= at;
        const box = jamBoxes[i];
        const focus = box.x + box.w / 2;
        const left = Math.max(W - IW, Math.min(0, W / 2 - focus * IW));
        const zoom = interpolate(frame, [at, at + 60], [1, 1.12], clamp);
        return (
          <div
            key={jam.name}
            style={{
              position: "relative",
              width: W,
              height: H,
              borderRadius: 22,
              overflow: "hidden",
              border: `4px solid ${on ? RED : "rgba(255,255,255,0.25)"}`,
              boxShadow: on ? `0 0 50px ${RED}66` : "none",
              opacity: show,
              transform: `translateY(${(1 - show) * 80}px)`,
            }}
          >
            <div
              style={{
                position: "absolute",
                left,
                top: 0,
                width: IW,
                height: H,
                filter: on ? "none" : "brightness(0.55) saturate(0.6)",
                transform: `scale(${zoom})`,
                transformOrigin: `${focus * 100}% ${(box.y + box.h / 2) * 100}%`,
              }}
            >
              <Img src={staticFile(jam.src)} style={{ width: "100%", height: "100%" }} />
              <DetectBox box={box} at={at + 4} pulse size={34} />
            </div>
            <div
              style={{
                position: "absolute",
                left: 0,
                right: 0,
                bottom: 0,
                padding: "50px 24px 18px",
                background: "linear-gradient(to top, rgba(3,12,26,0.92), rgba(3,12,26,0))",
                fontSize: 44,
                fontWeight: 800,
              }}
            >
              {jam.name}
            </div>
          </div>
        );
      })}
    </div>
  );
};

// 6a 끝 화면
export const EndCard: React.FC<{ dur: number }> = ({ dur }) => {
  const frame = useCurrentFrame();
  const open = interpolate(frame, [0, 34], [0, 150], { ...clamp, easing: Easing.out(Easing.cubic) });
  const rise = (d: number) => interpolate(frame, [d, d + 22], [0, 1], { ...clamp, easing: ease });
  const words = ["알아보고,", "경보하고,", "알립니다"];
  const colors = [sections[2].accent, sections[3].accent, sections[4].accent];
  const out = interpolate(frame, [dur - 26, dur], [1, 0], clamp);
  return (
    <AbsoluteFill style={{ background: DEEP }}>
      <AbsoluteFill
        style={{
          background: `radial-gradient(circle at 50% 38%, #12477f 0%, ${NAVY} 52%, ${DEEP} 100%)`,
          clipPath: `circle(${open}% at 50% 50%)`,
          alignItems: "center",
          justifyContent: "center",
          fontFamily: FONT,
          color: "white",
          opacity: out,
        }}
      >
        <AbsoluteFill
          style={{
            backgroundImage:
              "linear-gradient(rgba(255,255,255,0.04) 1px, transparent 1px), linear-gradient(90deg, rgba(255,255,255,0.04) 1px, transparent 1px)",
            backgroundSize: "96px 96px",
          }}
        />
        <div style={{ overflow: "hidden", height: 250, marginTop: 0 }}>
          <div
            style={{
              fontSize: 196,
              fontWeight: 800,
              letterSpacing: -7,
              lineHeight: "250px",
              transform: `translateY(${(1 - rise(14)) * 220}px)`,
            }}
          >
            {SYSTEM_NAME}
          </div>
        </div>
        <div style={{ width: interpolate(rise(24), [0, 1], [0, 420]), height: 8, borderRadius: 4, background: "#4da3ff", marginTop: 20 }} />
        <div style={{ display: "flex", gap: 30, marginTop: 50 }}>
          {words.map((w, i) => {
            const k = rise(34 + i * 12);
            return (
              <div
                key={w}
                style={{
                  fontSize: 78,
                  fontWeight: 800,
                  opacity: k,
                  transform: `translateY(${(1 - k) * 40}px)`,
                  borderBottom: `10px solid ${colors[i]}`,
                  paddingBottom: 6,
                }}
              >
                {w}
              </div>
            );
          })}
        </div>
      </AbsoluteFill>
    </AbsoluteFill>
  );
};

// 엔딩 둘째 화면: 검은 바탕에 흰 CI만
export const LogoCard: React.FC = () => {
  const frame = useCurrentFrame();
  const k = interpolate(frame, [6, 40], [0, 1], { ...clamp, easing: ease });
  return (
    <AbsoluteFill style={{ background: "black", alignItems: "center", justifyContent: "center" }}>
      <Img
        src={staticFile("stills/logo_white.png")}
        style={{ height: 190, opacity: k, transform: `scale(${interpolate(k, [0, 1], [0.94, 1])})` }}
      />
    </AbsoluteFill>
  );
};

// 3d 앞부분: 세 장치가 부품으로 펼쳐졌다가 하나로 합쳐진다
const TEAM = [
  { name: "AIoT 센싱", role: "감지", parts: ["라바콘", "라이다", "LED 링", "무선 통신"] },
  { name: "AI 이미징", role: "판단", parts: ["카메라", "승강 장치", "AI 연산 보드", "삼각대"] },
  { name: "관제", role: "알림", parts: ["경광등", "대시보드", "영상 검색", "실시간 알림"] },
];
export const Assemble: React.FC<{ joinAt: number }> = ({ joinAt }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const colors = [sections[1].accent, sections[2].accent, sections[3].accent];
  const join = interpolate(frame, [joinAt, joinAt + 34], [0, 1], { ...clamp, easing: Easing.inOut(Easing.cubic) });
  const offs = [
    [-150, -210],
    [150, -210],
    [-150, 150],
    [150, 150],
  ];
  return (
    <div style={{ position: "absolute", left: 84, right: 84, top: 150, height: 640, display: "flex", fontFamily: FONT, color: "white" }}>
      {TEAM.map((t, i) => {
        const head = spring({ frame: frame - i * 10, fps, config: { damping: 200 } });
        const done = spring({ frame: frame - joinAt - 26 - i * 8, fps, config: { damping: 12, stiffness: 150 } });
        return (
          <div key={t.name} style={{ flex: 1, position: "relative" }}>
            {t.parts.map((p, j) => {
              const show = spring({ frame: frame - 14 - i * 10 - j * 7, fps, config: { damping: 15, stiffness: 140 } });
              const x = offs[j][0] * (1 - join);
              const y = offs[j][1] * (1 - join) + 10;
              return (
                <div
                  key={p}
                  style={{
                    ...glass,
                    position: "absolute",
                    left: "50%",
                    top: "50%",
                    width: 264,
                    marginLeft: -132,
                    padding: "16px 0",
                    textAlign: "center",
                    fontSize: 40,
                    fontWeight: 700,
                    border: `2.5px solid ${colors[i]}aa`,
                    opacity: Math.min(1, show * 1.3) * (1 - join),
                    transform: `translate(${x}px, ${y}px) scale(${interpolate(show, [0, 1], [0.6, 1]) * (1 - join * 0.5)})`,
                  }}
                >
                  {p}
                </div>
              );
            })}
            <div
              style={{
                position: "absolute",
                left: "50%",
                top: "50%",
                width: 440,
                marginLeft: -220,
                marginTop: -120,
                padding: "26px 0 30px",
                textAlign: "center",
                borderRadius: 30,
                background: "rgba(6,23,48,0.86)",
                border: `4px solid ${colors[i]}`,
                boxShadow: `0 0 ${60 * done}px ${colors[i]}77`,
                opacity: interpolate(join, [0, 1], [head * 0.9, 1]),
                transform: `scale(${interpolate(join, [0, 1], [0.62, 0.9]) + done * 0.1})`,
              }}
            >
              <div style={{ fontSize: 62, fontWeight: 800 }}>{t.name}</div>
              <div style={{ fontSize: 96, fontWeight: 900, color: colors[i], lineHeight: 1.1, opacity: join }}>{t.role}</div>
            </div>
            {i > 0 ? (
              <svg width={70} height={64} viewBox="0 0 44 40" style={{ position: "absolute", left: -35, top: "50%", marginTop: -32, opacity: done }}>
                <path d="M4 20 H36 M24 7 L37 20 L24 33" fill="none" stroke="white" strokeWidth={6} strokeLinecap="round" strokeLinejoin="round" />
              </svg>
            ) : null}
          </div>
        );
      })}
    </div>
  );
};
