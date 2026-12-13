<div align="center">

# AIoT 필드 컨트롤

**공항 작업 현장을 지키는 온프레미스 비전 AI<br>회사 커스텀 유니폼과 현장 데이터를 학습하고, 사내 LLM이 스스로 자가 학습해 더 정확해집니다.**

![YOLO26](https://img.shields.io/badge/YOLO26-detection%20%2B%20pose-00a3e0)
![Gemma 4](https://img.shields.io/badge/Gemma%204-12B%20on--prem-4285f4)
![Jetson](https://img.shields.io/badge/Jetson-Orin%20Nano-76b900?logo=nvidia&logoColor=white)
![Spring Boot](https://img.shields.io/badge/Spring%20Boot-4-6db33f?logo=springboot&logoColor=white)
![Next.js](https://img.shields.io/badge/Next.js-16-000000?logo=nextdotjs&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-17%20%2B%20pgvector-4169e1?logo=postgresql&logoColor=white)
![Status](https://img.shields.io/badge/status-portfolio-lightgrey)

<img src="docs/media/hero.webp" width="720" alt="AIoT 라바콘, AI 카메라, 경광등과 4단계 기능 시연">

</div>

> 이 저장소는 <ins>실행용 배포판</ins>이 아니라 공항 작업 현장의 안전 문제를 <ins>해결해 온 과정</ins>을 기록한 것이며, <ins>학습 모델은 정리를 마친 뒤 공개할 예정</ins>입니다.

## 해결하려는 문제

- **작업 구역을 지키는 건 라바콘뿐이었습니다.** 여객이 구역 안으로 들어와도, 작업자가 쓰러져도 바로 알릴 방법이 없었습니다.
- **공개 데이터로 학습한 모델은 우리 현장을 몰랐습니다.** 와이셔츠·교복을 안전조끼로, 대머리와 패션 모자를 안전모로 잡았습니다. 신뢰도 기준을 0.8로 올려도 조끼 오탐이 남았습니다.
- **현장 영상은 밖으로 보낼 수 없습니다.** 감지와 판정을 사내에서 끝내야 했습니다.

## 팀

2인 팀 프로젝트입니다. 저([@Pororo1111](https://github.com/Pororo1111))는 **AI 소프트웨어**를 맡았습니다.

| 팀원 | 담당 |
|---|---|
| [@Pororo1111](https://github.com/Pororo1111) | **AI 소프트웨어** — 감지 모델 학습, 엣지 판정 규칙, 중앙 관제 서버, 관제 화면, 자가 학습 파이프라인 |
| 팀원 | **IoT 하드웨어** — AIoT 라바콘, 경광등 장치 설계·제작 |

## 핵심 기능

<table>
<tr>
<td width="50%" valign="top">
<img src="docs/media/01-sensing.jpg" alt="AIoT 라바콘 접근 경고"><br>
<b>01 현장 센싱 · AIoT 라바콘</b><br>
라이다로 접근을 감지해 빛과 소리로 경고합니다.
</td>
<td width="50%" valign="top">
<img src="docs/media/02-detection.jpg" alt="AI 카메라 감지"><br>
<b>02 AI 감지 · Domain-specific fine-tuning</b><br>
회사 유니폼으로 학습한 모델이 보호구 미착용과 쓰러짐을 찾습니다.
</td>
</tr>
<tr>
<td width="50%" valign="top">
<img src="docs/media/03-control.jpg" alt="통합 관제 화면"><br>
<b>03 통합 관제 · On-premise control center</b><br>
한 화면에서 보고, 프롬프트로 영상을 찾습니다.
</td>
<td width="50%" valign="top">
<img src="docs/media/04-self-training.jpg" alt="자가 학습 성과"><br>
<b>04 자가 학습 · Closed-loop self-training</b><br>
사내 LLM이 오탐을 골라 스스로 다시 학습합니다.
</td>
</tr>
</table>

## 성과

<img src="docs/media/results.svg" width="100%" alt="PPE 탐지 모델 오탐 개선 성과">

<sub>개선 전 모델과 현재 현장 배포 모델을 같은 사진·같은 기준으로 비교했습니다. 남은 과제는 의자에 걸린 재킷을 사람으로 잡는 오탐입니다. 평가 방법과 한계: <a href="docs/reports/PPE_오탐개선_성과_20261021.pdf">성과 보고서</a></sub>

## 시스템 구조

<img src="docs/media/architecture.svg" width="100%" alt="시스템 구조">

## TODO

- [ ] 학습 모델 공개

---

<sub>YOLO26 · YOLO-pose · ByteTrack · Gemma 4 12B (Ollama) · open_clip · Spring Boot 4 · MyBatis · PostgreSQL 17 + pgvector · Next.js 16 · MediaMTX · Jetson Orin Nano — 서버 구성과 개발 문서는 <a href="docs/SERVER.md">docs/SERVER.md</a></sub>
