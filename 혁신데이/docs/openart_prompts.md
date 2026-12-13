# 시작 프레임 이미지와 영상 프롬프트 (4블록 시나리오 기준)

컷 번호는 `docs/scenario.md`와 같다. AI 영상 컷은 1a, 1b, 1c, 2a, 2c이고 3a는 실물 촬영이 안 될 때만 만든다.

## 원칙
- 제품이 현장에 설치된 실제 사진이 없다. 참고 사진으로 이미지를 먼저 만들고, 확정된 이미지를 영상의 시작 프레임으로 쓴다.
- **기준 장면 한 장을 먼저 만들어 확인받는다.** 나머지 이미지는 모두 기준 장면을 참고 사진으로 넣어 파생시킨다.
- 영상은 HappyWan, 시작 프레임으로 영상 만들기, 5초, 720p, 소리 없음, 표준 모드. 클립 하나에 450크레딧이다. 확정된 이미지로 컷당 한 번만 뽑는다.
- 크레딧은 한 달 4,000이다. 예상: 이미지 약 240~360, 영상 2,250.
- 외부 서비스에는 `gen/openart/`의 얼굴을 흐린 사진과 `gen/keyframes/`의 결과물만 올린다.
- 저장: 이미지는 `gen/keyframes/b<컷>.png`, 영상은 `video/public/clips/b<컷>.mp4`. 영상을 넣으면 `video/src/scenes.ts`의 `clip`을 채운다.

## 참고 사진

| 이름 | 파일 | 내용 |
|---|---|---|
| 현장 | `gen/keyframes/site_clean.jpg` | 탑승구 123 앞 붐리프트 작업. 얼굴 흐림, 리프트 상표 지움 |
| 노드 앞 | `gen/openart/s3_ref_cone_nodes_front.jpg` | 책상 위 노드 3개 |
| 노드 옆 | `gen/openart/s3_ref_cone_nodes_side.jpg` | 노드 옆모습 |
| 노드 위 | `gen/openart/s4_ref_cone_node_top.jpg` | 노드 윗모습 |
| 유니폼 | `gen/openart/s2_ref_worker_helmet_uniform.jpg` | 흰 안전모, 남색 근무복 |
| 여객 통로 | `gen/openart/s4_plate_passengers_walking.jpg` | 캐리어를 끄는 여객들 |
| 팝업 카메라 | `gen/openart/s5_ref_popup_camera_tripod.jpg` | 삼각대 위 카메라. 멀리서 찍어 해상도가 낮다 |

노드 생김새(프롬프트에 항상 넣는 설명):
> a small light-grey weatherproof plastic box with latches, a clear cylindrical dome on top, a ring of small LEDs inside the dome, and a black round LiDAR puck mounted on top of the dome, with a short black antenna

이미지 프롬프트 끝에 붙이는 공통 문구:
> photorealistic photo, bright clean airport terminal lighting, polished granite floor with reflections, 16:9, no readable text or logos, people seen from behind or far away with no identifiable faces

영상 프롬프트 끝에 붙이는 공통 문구:
> realistic motion, no morphing, no text, static camera

## 이미지 1 기준 장면 (모든 컷의 출발점)
- 참고: 현장, 노드 앞, 노드 옆, 노드 위
- 프롬프트: Using the first image as the location, show the red compact tracked boom lift standing on the polished floor of the airport concourse next to the moving walkway. Around the lift, four orange traffic cones stand in a square, marking a work zone about three metres wide. On top of each cone sits the device from the reference images, fitted onto the cone tip: (노드 생김새). Wide shot from standing height so that all four cones, the lift and the walkway are visible. A worker in a white safety helmet and navy work uniform stands inside the cones next to the lift, seen from behind.
- 확인할 것: 노드가 실물과 같은가(회색 상자, 투명 돔, 검은 라이다, LED 링). 라바콘 네 개가 사각형인가. 글자나 상표가 없는가.

## 이미지 2 문제 장면 → 컷 1a
- 참고: 기준 장면, 여객 통로
- 프롬프트: Same location and camera as the first image, but the cones are plain orange traffic cones with nothing on top. A passenger pulling a suitcase walks toward the work zone with head down, looking at a smartphone held in one hand, about two steps from walking between two cones. The worker inside the zone has their back turned. Passenger seen from the side and slightly behind.
- 영상: The passenger keeps walking forward while looking down at the phone, pulling the suitcase, and is about to step between the cones into the work zone. The worker keeps working with their back turned and does not notice.

## 이미지 3 노드 꽂기 → 컷 1b
- 참고: 기준 장면, 노드 앞, 노드 옆, 유니폼
- 프롬프트: Close low-angle shot of one orange traffic cone in the same airport location. Gloved hands of a worker in navy uniform hold the device just above the tip of the cone: (노드 생김새). The boom lift and the other cones are out of focus in the background.
- 영상: The worker lowers the device onto the tip of the cone and lets go. The LED ring inside the clear dome lights up soft green. The black LiDAR puck on top starts spinning slowly.

## 이미지 4 경고 장면 → 컷 1c
- 참고: 이미지 2, 기준 장면
- 프롬프트: Same camera, location and passenger as the first image, but now every cone carries the device from the second image on its tip. The LED ring of the cone nearest to the passenger glows amber on the side facing the passenger. The passenger is still looking down at the phone, about two steps from the cone.
- 영상: As the passenger steps closer, the LED ring on the nearest cone turns from amber to bright flashing red. The passenger looks up from the phone, stops, and steps back away from the cones.
- 거리 숫자와 구석 평면도는 Remotion에서 그린다.

## 이미지 5 팝업 카메라 → 컷 2a
- 참고: 기준 장면, 팝업 카메라
- 프롬프트: In the same airport location, a black camera tripod stands just outside the coned work zone. On the tripod sits a compact light-grey box with a closed lid on top. Work zone with cones, devices and boom lift in the background.
- 영상: The lid opens and a small camera head rises smoothly out of the top of the box on a slim metal linear actuator, then turns slowly toward the work zone.

## 이미지 6 구역 안 작업자 → 컷 2c
- 참고: 기준 장면, 유니폼
- 프롬프트: The same coned work zone seen from a high fixed angle like a CCTV camera. A worker in white safety helmet and navy work uniform stands next to the boom lift inside the cones. All four cones with devices are visible.
- 영상: The worker slowly staggers, sinks to their knees and collapses onto the floor, lying still on their side inside the coned zone.
- 결과가 어색하면 "서 있는 작업자"와 "바닥에 누운 작업자" 정지 이미지 두 장으로 대신한다.

## 컷 3a 관제실 경광등 (실물 촬영이 안 될 때만)
- 참고: `s6_ref_beacon_tower.jpg`, `s6_ref_beacon_tower_b.jpg`, `s6_ref_control_room.jpg`
- 이미지: A control room desk with monitors showing camera feeds. On the desk stands the signal tower from the reference: white base box with a three-colour stack light, red on top, amber in the middle, green at the bottom. Only the green segment is lit.
- 영상: The green light turns off and the red segment at the top starts flashing brightly, casting red light on the desk. An operator in the foreground turns toward the monitors.

## 더 있으면 좋은 사진
- 라바콘에 노드를 실제로 꽂은 모습, LED가 켜진 모습.
- 팝업 카메라를 가까이서 찍은 사진(숨은 상태, 올라온 상태).
