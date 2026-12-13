<div align="center">

# FIELD CONTROL

**On-premise vision AI for airport work-zone safety — custom-trained on company PPE,<br>self-improving through human-in-the-loop feedback.**

![YOLO26](https://img.shields.io/badge/YOLO26-detection%20%2B%20pose-00a3e0)
![Gemma 4](https://img.shields.io/badge/Gemma%204-12B%20on--prem-4285f4)
![Jetson](https://img.shields.io/badge/Jetson-Orin%20Nano-76b900?logo=nvidia&logoColor=white)
![Spring Boot](https://img.shields.io/badge/Spring%20Boot-4-6db33f?logo=springboot&logoColor=white)
![Next.js](https://img.shields.io/badge/Next.js-16-000000?logo=nextdotjs&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-17%20%2B%20pgvector-4169e1?logo=postgresql&logoColor=white)
![Status](https://img.shields.io/badge/status-portfolio-lightgrey)

<img src="docs/media/hero.gif" width="720" alt="AIoT 라바콘, AI 카메라, 경광등과 4단계 기능 시연">

</div>

> 이 저장소는 <ins>실행용 배포판</ins>이 아니라 공항 작업 현장의 안전 문제를 <ins>해결해 온 과정</ins>을 기록한 것이며, <ins>학습 모델은 정리를 마친 뒤 공개할 예정</ins>입니다.

## 해결하려는 문제

- **작업 구역을 지키는 건 라바콘뿐이었습니다.** 여객이 구역 안으로 들어와도, 작업자가 쓰러져도 바로 알릴 방법이 없었습니다.
- **공개 데이터로 학습한 모델은 우리 현장을 몰랐습니다.** 와이셔츠·교복을 안전조끼로, 대머리와 패션 모자를 안전모로 잡았습니다. 신뢰도 기준을 0.8로 올려도 조끼 오탐이 남았습니다.
- **현장 영상은 밖으로 보낼 수 없습니다.** 감지와 판정을 사내에서 끝내야 했습니다.

## 팀

| 역할 | 담당 |
|---|---|
| IoT 하드웨어 | AIoT 라바콘, 경광등 장치 설계·제작 (팀원 1명) |
| AI · 소프트웨어 | 감지 모델 학습, 엣지 판정 규칙, 중앙 관제 서버, 관제 화면, 자가 학습 파이프라인 ([@Pororo1111](https://github.com/Pororo1111)) |

## 핵심 기능

<table>
<tr>
<td width="50%" valign="top">
<img src="docs/media/01-sensing.jpg" alt="AIoT 라바콘 접근 경고"><br>
<b>01 현장 센싱 · AIoT 라바콘</b><br>
라바콘을 꽂으면 그 자리가 작업 구역이 됩니다. 라이다로 사람이 다가오는 것을 감지해 빛과 소리로 경고하고, 경광등과 연동합니다.
</td>
<td width="50%" valign="top">
<img src="docs/media/02-detection.jpg" alt="AI 카메라 감지"><br>
<b>02 AI 감지 · Domain-specific fine-tuning</b><br>
Jetson에서 YOLO26이 사람·안전조끼·라바콘·안전모·신호탑·스마트콘 6종을 실시간으로 찾습니다. 회사 작업복·안전모와 자체 장치로 직접 학습했습니다. YOLO-pose와 ByteTrack으로 쓰러짐을 판정하고, Gemma가 원본 사진으로 다시 확인합니다.
</td>
</tr>
<tr>
<td width="50%" valign="top">
<img src="docs/media/03-control.jpg" alt="통합 관제 화면"><br>
<b>03 통합 관제 · On-premise control center</b><br>
장치 상태, 침입·쓰러짐 이벤트, 경광등 상태를 한 화면에서 봅니다. "작업 구역에서 쓰러진 사람"처럼 말로 영상을 찾고, 원본으로 바로 확인합니다.
</td>
<td width="50%" valign="top">
<img src="docs/media/04-self-training.jpg" alt="자가 학습 성과"><br>
<b>04 자가 학습 · Closed-loop self-training</b><br>
관리자가 고친 오탐은 <b>판단 기억(RAG)</b>으로 남아 다음 판정에 쓰입니다. 매일 Gemma 또는 선생님 모델(Claude)이 쌓인 사진을 판별하고, 모이면 이어학습 → 평가 → 장치 배포까지 자동으로 이어집니다.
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
