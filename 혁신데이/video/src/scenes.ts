// 공통 값. 문구·색·감지 박스 좌표는 여기서 고친다. (docs/scenario.md와 맞춘다)
import { continueRender, delayRender, staticFile } from "remotion";

export const FPS = 30;
export const SYSTEM_NAME = "지능형 안전관리 시스템";
export const COMPANY_NAME = "인천공항시설관리";
export const FONT = '"Pretendard", "Noto Sans KR", "Malgun Gothic", sans-serif';

export const NAVY = "#061730";
export const DEEP = "#030c1a";
export const RED = "#ff4b4b";
export const AMBER = "#ffb020";
export const GREEN = "#2fd67b";

// 글꼴을 내려받을 때까지 렌더를 기다린다
if (typeof document !== "undefined") {
  const handle = delayRender("Pretendard 글꼴");
  const face = new FontFace(
    "Pretendard",
    `url(${staticFile("fonts/PretendardVariable.woff2")}) format("woff2")`,
    { weight: "100 900" },
  );
  face
    .load()
    .then(() => {
      document.fonts.add(face);
      continueRender(handle);
    })
    .catch(() => continueRender(handle));
}

export type SectionDef = { no: string; label: string; title: string; accent: string };

// 순번 0은 여는 장면, 5는 끝 장면이라 진행 막대에 나오지 않는다
export const sections: SectionDef[] = [
  { no: "", label: "이제까지의 안전보조장치", title: "", accent: "#b9c8da" },
  { no: "01", label: "현장 센싱", title: "AIoT가 눈을 뜹니다", accent: "#1fd1bd" },
  { no: "02", label: "AI 감지", title: "카메라가 안전에 눈을 뜹니다", accent: "#4da3ff" },
  { no: "03", label: "통합 관제", title: "모든 것이 한눈에 관제됩니다", accent: "#ff9838" },
  { no: "04", label: "자가 학습", title: "스스로 학습합니다", accent: "#3ddc84" },
  { no: "", label: "", title: "", accent: "#b9c8da" },
];

// 감지 박스. 좌표는 화면 크기에 대한 비율이다.
export type BoxDef = { x: number; y: number; w: number; h: number; label: string; color: string };

// 2b 현장 사진(stills/b2b.jpg)을 후보 모델(model-b7bbf8a0-20261207)로 추론해 나온 좌표와 신뢰도.
export const b2bBoxes: BoxDef[] = [
  { x: 0.296, y: 0.265, w: 0.051, h: 0.274, label: "작업자 0.95", color: GREEN },
  { x: 0.306, y: 0.264, w: 0.019, h: 0.029, label: "안전모 0.81", color: GREEN },
  { x: 0.084, y: 0.3, w: 0.019, h: 0.057, label: "여객 0.91", color: AMBER },
];

// 아래 박스는 연출용이다(실제 추론 결과가 아니라 화면에서 눈으로 잡은 위치).
export const sparkBox: BoxDef = { x: 0.335, y: 0.37, w: 0.1, h: 0.21, label: "스파크·연기", color: RED };
export const capBox: BoxDef = { x: 0.283, y: 0.625, w: 0.056, h: 0.085, label: "세이프티 바 빠짐", color: RED };
export const fallBox: BoxDef = { x: 0.27, y: 0.65, w: 0.17, h: 0.14, label: "쓰러짐", color: RED };
export const jamBoxes: BoxDef[] = [
  { x: 0.39, y: 0.55, w: 0.22, h: 0.31, label: "끼임", color: RED },
  { x: 0.46, y: 0.64, w: 0.17, h: 0.2, label: "끼임", color: RED },
  { x: 0.375, y: 0.44, w: 0.125, h: 0.33, label: "끼임", color: RED },
];

// 2f 세이프티 바(노란색 바)가 빠진 자리. 연출용.
export const barBox: BoxDef = { x: 0.495, y: 0.585, w: 0.115, h: 0.085, label: "세이프티 바 빠짐", color: RED };

// 1c·2c 현장 5곳에 얹는 감지 표시. 후보 모델(model-b7bbf8a0-20261207)로 추론한 좌표와 신뢰도다(tools/site_boxes.py).
export const siteBoxes: BoxDef[][] = [
  [
    { x: 0.463, y: 0.47, w: 0.164, h: 0.456, label: "작업자 0.94", color: GREEN },
    { x: 0.607, y: 0.232, w: 0.1, h: 0.649, label: "작업자 0.96", color: GREEN },
    { x: 0.86, y: 0.377, w: 0.037, h: 0.19, label: "여객 0.88", color: AMBER },
  ],
  [
    { x: 0.437, y: 0.192, w: 0.09, h: 0.243, label: "고소 작업자 0.76", color: GREEN },
    { x: 0.595, y: 0.39, w: 0.071, h: 0.457, label: "작업자 0.95", color: GREEN },
    { x: 0.619, y: 0.392, w: 0.035, h: 0.05, label: "안전모 0.89", color: GREEN },
  ],
  [
    { x: 0.366, y: 0.328, w: 0.141, h: 0.6, label: "작업자 0.96", color: GREEN },
    { x: 0.446, y: 0.327, w: 0.052, h: 0.086, label: "안전모 0.89", color: GREEN },
    { x: 0.551, y: 0.368, w: 0.037, h: 0.198, label: "보행자 0.94", color: AMBER },
  ],
  [
    { x: 0.614, y: 0.145, w: 0.137, h: 0.557, label: "작업자 0.94", color: GREEN },
    { x: 0.494, y: 0.323, w: 0.05, h: 0.068, label: "안전모 0.92", color: GREEN },
    { x: 0.333, y: 0.429, w: 0.05, h: 0.239, label: "여객 0.95", color: AMBER },
  ],
  [
    { x: 0.533, y: 0.239, w: 0.112, h: 0.579, label: "작업자 0.92", color: GREEN },
    { x: 0.407, y: 0.51, w: 0.044, h: 0.084, label: "안전모 0.94", color: GREEN },
    { x: 0.769, y: 0.44, w: 0.02, h: 0.1, label: "여객 0.81", color: AMBER },
  ],
];

// 2b 표정 달린 카메라가 바라보는 구도에 얹는 감지 표시. 연출용.
export const camBoxes: BoxDef[] = [
  { x: 0.352, y: 0.24, w: 0.072, h: 0.44, label: "작업자", color: GREEN },
  { x: 0.436, y: 0.27, w: 0.058, h: 0.37, label: "작업자", color: GREEN },
  { x: 0.048, y: 0.33, w: 0.046, h: 0.18, label: "여객", color: AMBER },
];
