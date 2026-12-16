# API 계약 v1

공개 API는 `/api` 하위입니다. 현재 로컬 개발은 Next.js rewrite, 별도 운영 구성은 Nginx를 통해 Spring Boot로 전달합니다. 전체 구조는 [통합 아키텍처](ARCHITECTURE.md)를 따릅니다. 별도 표기가 없으면 JSON 요청·응답입니다.
시각은 UTC ISO 8601(`2026-09-22T01:00:00Z`)로 교환합니다. DB는 timestamptz를 사용합니다.

## 관리자 인증

- `GET /api/auth/csrf`: 익명 접근 가능. `{ "headerName": "X-CSRF-TOKEN", "token": "..." }` 반환. 세션 쿠키도 함께 유지합니다.
- `POST /api/auth/login`: **application/x-www-form-urlencoded**의 `username`, `password` 및 CSRF 응답의 헤더를 전송. 성공 200 `{ "authenticated": true }`, 실패 401. 성공 시 세션 ID가 교체됩니다.
- `GET /api/auth/me`: 200 `{ "username": "admin" }`, 미인증 401.
- `POST /api/auth/logout`: 현재 세션의 CSRF 필요, 성공 204. 로그인 뒤 CSRF 토큰을 다시 조회하세요.

Nginx 운영 구성에서 로그인 속도를 제한합니다. 현재 로컬 Next.js 경로에는 이 Nginx 제한이 적용되지 않습니다. 초과 시 429이며 프론트엔드에서 재시도 안내를 표시합니다.

## IoT 공통

`Authorization: Bearer <장치별 토큰>`이 필요합니다. 토큰은 중앙에서 사전 발급·등록합니다. 장치 ID는 토큰 소유자와 같아야 합니다. 관리자 쿠키로 대체할 수 없습니다. CSRF는 필요 없습니다.

### POST /api/iot/register

```json
{"deviceId":"iot-001","name":"현장 1"}
```

장치 ID는 영문·숫자·밑줄·하이픈 1~64자, 이름은 공백만으로 구성할 수 없으며 최대 120자입니다. 성공 200 `{"registered":true}`. 반복 호출은 동일 장치 정보를 갱신합니다. 사전 발급하지 않은 ID를 생성하는 API가 아닙니다.

### POST /api/iot/heartbeat

```json
{"deviceId":"iot-001","modelName":"best.pt","runtimeStatus":"RUNNING"}
```

모델명은 최대 200자(정보가 없으면 빈 문자열). 상태는 `RUNNING`, `STOPPED`, `STALE`, `ERROR`, `UNKNOWN`. 요청에 선택 필드 `activeSha256`(현재 활성 모델 SHA-256, 소문자 64자리)을 보낼 수 있으며 생략하면 이전 값을 유지한다. 성공 200 `{"accepted":true,"monitoring":null,"deployment":null,"restart":null,"logRequest":null,"streamRequest":null}`(`streamRequest`는 아래 송출 임대 절). 중앙 관리자가 감시 중지·재개를 요청했으면 `monitoring`은 `{"commandId":"UUID","action":"PAUSE|RESUME","requestedAt":"UTC"}`이며 같은 명령은 반영 뒤에도 같은 commandId로 계속 전달된다. IoT는 마지막으로 적용한 commandId를 저장하고 처음 보는 commandId만 적용한 뒤, 감시 상태를 `runtimeStatus`(감시 중 `RUNNING`, 중지 `STOPPED`)로 보고한다(V18). 먼저 등록해야 하며 5초마다 호출합니다(2026-09-28 10초에서 변경). 마지막 수신 시각은 중앙 서버 시각입니다.

### 장치 진단: 명령 반영 확인·재시작·로그 (V22, 2026-09-28)

heartbeat 요청에 선택 필드를 더 보낼 수 있다. 보내지 않으면 기존과 같다.

| 필드 | 의미 |
|---|---|
| `monitoringCommandId` | 마지막으로 적용한 감시 명령 commandId(UUID). 중앙은 현재 명령과 같으면 "반영됨"으로 표시하고, 반영됐는데 감지가 안 되면 대기 대신 오류를 보여 준다. 생략하면 이전 값을 유지한다. |
| `restartCommandId` | 마지막으로 처리한 재시작 명령 commandId(UUID). 생략하면 이전 값을 유지한다. |
| `lastError` | 현재 오류 요약(최대 500자, 예: 카메라 열기 실패). 매 heartbeat의 값으로 바뀌며 생략·null이면 오류 없음으로 본다. |
| `startedAt` | IoT API 프로세스 기동 시각(UTC). 재시작 확인에 쓴다. |

heartbeat 응답에 두 필드가 추가된다. 둘 다 요청 후 2분이 지나면 전달하지 않는다(오래된 명령이 나중에 실행되지 않도록).

- `restart`: `{"commandId":"UUID","target":"WORKER|API|ALL","requestedAt":"UTC"}` 또는 null. IoT가 `restartCommandId`로 처리를 보고하면 더 이상 전달하지 않는다. IoT는 처리한 commandId를 **재시작 전에** 디스크에 저장하고, 다음 heartbeat에서 보고한 뒤 해당 서비스를 재시작한다(API 재시작 시 저장된 값을 기동 후 보고). 대상 서비스 이름 매핑은 IoT가 정한다.
- `logRequest`: `{"requestId":"UUID","lines":20~2000,"requestedAt":"UTC"}` 또는 null. IoT는 서비스별 최근 `lines`줄을 `POST /api/iot/logs`로 올린다. 받은 뒤에는 null이다.

`POST /api/iot/logs` (장치 Bearer):

```json
{"deviceId":"iot-jetson-001","requestId":"UUID","collectedAt":"2026-09-28T07:00:00Z",
 "logs":[{"service":"iot-api","text":"...\n..."},{"service":"iot-worker","text":"..."}]}
```

- 서비스 이름은 영문·숫자·`_.@-` 1~64자, 1~6개, 이름 중복 불가. 서비스별 text 최대 262,144자. 비밀값(토큰 등)을 로그에 넣어 보내지 않는다.
- 성공 200 `{"accepted":true,"duplicate":false}`. 같은 requestId 재전송은 `duplicate:true`. 현재 요청과 다른 requestId는 409 `LOG_REQUEST_MISMATCH`. 장치별 마지막 응답만 보관한다.

관리 API(관리자 세션, 쓰기는 CSRF):

- `GET /api/devices/{id}`: 장치 한 대. 목록 항목과 같은 형식이며 `monitoringApplied`, `lastError`, `startedAt`, `restartTarget`, `restartRequestedAt`, `restartApplied`가 목록에도 포함된다. `modelDisplayName`은 활성 해시(`activeSha256`) 또는 IoT가 보고한 `modelName`(배포 모델 UUID)으로 중앙 모델 목록에서 찾은 모델 이름이며, 찾지 못하면 null이다.
- `POST /api/devices/{id}/restart` `{"target":"WORKER|API|ALL"}`: 오프라인 장치는 409 `DEVICE_OFFLINE`, 없는 장치 404.
- `POST /api/devices/{id}/logs/request` `{"lines":300}`(20~2000): 오프라인 409. 응답은 아래 GET과 같다.
- `GET /api/devices/{id}/logs`: `{"request":{requestId,requestedAt,lines}|null,"pending":bool,"logs":[{service,requestId,content,collectedAt,receivedAt}]}`.

### POST /api/iot/events

```json
{
  "eventId":"9702c936-9192-4c2a-bbc7-ff6cc3aa9456",
  "deviceId":"iot-001",
  "cameraId":"camera-01",
  "zoneId":"zone-01",
  "type":"INTRUSION_START",
  "occurredAt":"2026-09-22T01:00:00Z",
  "objectCount":1
}
```

- 카메라·영역 ID는 공백만으로 구성할 수 없으며 최대 64자입니다.
- 유형은 `INTRUSION_START` 또는 `INTRUSION_END`, 객체 수는 0~1,000,000 정수입니다.
- 발생 시각은 필수이며 서버보다 5분 초과 미래면 400입니다. 과거 미전송 이벤트는 허용합니다.
- 성공 200: `{"accepted":true,"duplicate":false,"eventId":"..."}`.
- 동일 UUID 재전송도 200이며 `duplicate:true`. **같은 UUID의 내용을 갱신하지 않습니다.** 발신자는 최초 payload를 유지해야 합니다.
- 다른 장치가 사용한 UUID이면 409. 이벤트 수신은 heartbeat를 대체하지 않습니다.
- 침입 판정 규칙(2026-10-17 합의, IoT 703bde3 구현·운영 반영, 실제 카메라·중앙 연동 미검증): 작업자가 아닌 사람의 박스가 다각형 영역과 박스 면적의 2% 이상 겹치면 침입이다(이전 발 위치 기준점 방식은 폐지). 작업자는 안전모(신뢰도 0.8 이상) 또는 조끼(0.4 이상)가 사람 박스에 연결된 사람이며, 추적 ID별로 최근 2초 안에 2회·30% 이상 연결되면 작업자가 되고 3초 유지된다. 영역은 라바콘 바닥점 다각형 원래 크기(확장 미적용)이고, 시작은 침입 프레임 2개 연속, 종료는 침입 아님 2초 지속이다. `objectCount`는 작업자를 뺀 침입자 수다. 참고 구현은 `scripts/zone_rules.py`, 테스트는 `tests/test_zone_rules.py`. 중앙 수신 계약은 바뀌지 않는다.

### 침입 기록·침입 경광등 (2026-10-31, V41)

통합 관제의 침입 기록은 침입 시작마다 대표 사진 카드를 격자로 쌓고, 카드를 누르면 그 구간 녹화 클립을 재생한다. 중앙 Mac에 USB로 연결된 경광등(Pico 2 W + 4채널 릴레이, GP20 빨강·GP19 노랑·GP18 초록)은 한 번에 한 색만 켠다: 열린 비작업자 침입이면 빨강, 라이다 1m 이내 접근이면 노랑(V44, 아래 관제실 경광등 색 절), 그 밖에는 항상 초록이다(기본 색, 2026-12-01부터 감시 중인 장치가 없을 때·관리자가 끈 원인이 남아 있을 때도 초록. 이전에는 모두 껐다).

| API | 인증 | 동작 |
|---|---|---|
| `GET /api/intrusions?deviceId=&from=&to=&includeTest=false&page=0&size=24` | 관리자 세션 | `INTRUSION_START` 최신순 페이지(size 1~60). `includeTest=false`면 테스트 영상 카메라(`INTRUSION_TEST_CAMERAS`, 기본 `test-video*`)를 뺀다 |
| `GET /api/intrusions/{eventId}/thumbnail` | 관리자 세션 | 침입 시각 ±5초 안에서 가장 가까운 장치 원본 사진(오버레이 없음, JPEG). 없으면 404 `THUMBNAIL_NOT_FOUND` |
| `GET /api/beacon` | 관리자 세션 | 경광등 상태(아래) |
| `POST /api/beacon/silence` | 관리자 세션 + CSRF | 관리자 끄기(빨강·노랑): 지금까지 받은 침입 시작과 지금 색이 된 장치 신호·판정 불가는 무시하고, 이후 새 침입 시작이 오거나 장치 색이 바뀌었다 다시 오면 다시 켠다. 끈 원인이 남아 있는 동안은 초록이다(2026-12-01 이전에는 모두 끔) |
| `POST /api/beacon/pause` | 관리자 세션 + CSRF | 일시정지(V46, 2026-12-16): 본문 `{"minutes":1~480}`. 그 시각까지 빨강·노랑·초록을 모두 끄고(경보음도 꺼짐), 지나면 자동으로 원래 규칙으로 돌아간다. 다시 부르면 지금부터 새로 계산. 응답·`GET /api/beacon`에 `paused`·`pausedUntil`·`pausedBy`, 워커 sync 응답에 `paused`. 원인 계산은 그대로라 화면에 보인다 |
| `POST /api/beacon/resume` | 관리자 세션 + CSRF | 일시정지 즉시 해제 |
| `POST /internal/ai/beacon/sync` | 워커 Bearer(loopback) | 워커가 `{state(빨강): ON\|OFF\|UNKNOWN, yellow·green(생략 시 UNKNOWN), connected, enabled, port, error, reason}`를 보고하고 `{on(빨강), yellow, green, watching, causes, signals, yellowReason}`를 받는다. 색별 실제 상태가 바뀔 때만 `beacon_log`(`color` RED·YELLOW·GREEN)에 남긴다 |

| 침입 항목 필드 | 의미 |
|---|---|
| `startedAt`·`endedAt` | 시작 시각과, 같은 장치·카메라·영역의 다음 침입 이벤트가 `INTRUSION_END`일 때 그 시각(다음이 `START`거나 없으면 null) |
| `status` | `ENDED`(종료 수신), `ACTIVE`(진행 중: 장치 온라인·RUNNING·최대 유지 시간 이내, 경광등 조건과 같고 제외 카메라도 표시), `NO_END`(종료 기록 없음) |
| `hasThumbnail`·`test` | 대표 사진 여부, 테스트 영상 카메라(`INTRUSION_TEST_CAMERAS`, 기본 `test-video*`, 경광등 제외 설정과 별개) 여부 |
| `objectCount` | 작업자를 뺀 침입자 수(IoT 값) |

경광등 켜기 규칙(Spring `IntrusionService`): 장치·카메라·영역마다 최근 침입 이벤트가 `INTRUSION_START`이고, 제외 카메라(`BEACON_EXCLUDE_CAMERAS`, 기본 `test-video*`)가 아니며, 장치가 온라인(30초 이내 수신)이고 `runtimeStatus=RUNNING`이며, 시작을 받은 지 최대 유지 시간(`BEACON_MAX_HOLD_SECONDS`, 기본 300초) 이내이고, 관리자 끄기 뒤에 받은 시작이면 켠다. IoT는 영역 재탐색·사람 검출 꺼짐·결과 끊김 때 END를 보내지 않으므로 최대 유지 시간이 끄는 장치다. 작업자 제외 판정은 IoT가 한다(위 침입 판정 규칙).

heartbeat 카메라별 현재 침입 상태(V43, 선택): `POST /api/iot/heartbeat` 본문에 `intrusionStates: [{cameraId, zoneId, state}]`(최대 16개)를 보낼 수 있다. `state`는 `INTRUSION`(침입 판정 active, START와 같은 디바운스), `CLEAR`(영역 locked·판정 신뢰·침입 아님), `UNKNOWN`(영역 탐색 중·사람 검출 꺼짐·결과 끊김·워커 비정상·감시 일시중지 등 판정 불가)이다. 필드를 보내면 목록에 없는 카메라는 판정 안 함으로 보고 저장된 상태를 지운다(일시중지면 빈 배열). 생략하면 이전 상태를 건드리지 않는다. 마지막으로 필드를 보낸 heartbeat가 30초 이내이고 장치가 온라인·RUNNING이면 경광등은 침입 이벤트와 현재 상태 중 **나중에 받은 신호**를 따른다(heartbeat는 5초 주기라 이벤트보다 늦을 수 있다): START 뒤에 받은 상태가 `INTRUSION`이 아니면 빨강을 끄고, 마지막 이벤트 뒤에 받은 상태가 `INTRUSION`이면 START 전이거나 최대 유지 시간이 지나도 빨강을 켠다(원인 `eventId`는 null). `UNKNOWN` 카메라로는 색을 바꾸지 않는다(V44 이전에는 초록만 껐고, 2026-11-08~10에는 노랑을 켰다. IoT가 카메라를 자주 바꿔 그때마다 잠깐 `UNKNOWN`이 되므로 2026-11-10 뺐다. `GET /api/beacon` `unknown`으로만 표시한다). 필드를 보내지 않는 장치는 START·END·최대 유지 시간 규칙만 쓴다. 잘못된 값은 400 `INVALID_REQUEST`. 침입 이벤트 outbox·START/END 규칙은 그대로다.

`GET /api/beacon` 응답: `on`·`yellow`·`green`(빨강·노랑·초록을 켤지 여부, 하나만 true), `watching`(온라인이고 RUNNING이거나 `signalLight`를 보내는 장치 수), `unknown`(`signalLight`를 보내지 않는 장치의 판정 불가 카메라 있음, 색에는 반영하지 않음), `yellowReason`(노랑 원인 요약), `signals[]`(아래), `state`·`yellowState`·`greenState`(워커가 보드에서 확인한 실제 상태, 워커 보고가 10초 넘게 없으면 `UNKNOWN`), `connected`, `enabled`, `workerAlive`, `port`, `lastError`, `reportedAt`, `silencedAt`·`silencedBy`, `causes[]`(eventId·deviceId·deviceName·cameraId·zoneId·occurredAt·objectCount), `recent[]`(최근 변화 10건, `color` 포함), `maxHoldSeconds`.

호스트 워커 `ai-worker/beacon.py`(dev.py `beacon`): `BEACON_ENABLED=1`일 때만 보드(115200bps)를 연다. 포트(2026-12-07): `BEACON_PORT`를 주면 그 포트만 쓰고, 비우면 Raspberry Pi 제조사 ID(0x2E8A) USB 시리얼 장치만 후보로 삼아(다른 회사 장치에는 아무것도 보내지 않음) `VERSION beacon-3`에 응답하는 보드를 쓴다. 이번 실행에서 연결했던 보드의 일련번호를 먼저 시도하므로 꽂는 구멍이 바뀌어도 따라가고, `BEACON_SERIAL`(USB 일련번호)을 주면 그 보드만 쓴다. 포트는 독점(exclusive)으로 연다. 보드 펌웨어는 `firmware/pico-beacon/main.py`(beacon-3, 2026-11-08: `RED|YELLOW|GREEN ON|OFF`·`ALL OFF`·`STATUS ALL`→`STATE GREEN=.. RED=.. YELLOW=..`·`VERSION`, 이전 명령 `ON`·`OFF`·`STATUS`는 초록 GP18 호환, GP21은 쓰지 않음)다. 후보 중 `VERSION beacon-3`에 응답하는 보드가 없으면 포트별 이유를 오류로 보고한다(다른 장치이거나 이전 펌웨어). 0.5초마다 보고·적용하고 2초마다 `STATUS ALL`로 확인하며, 한 색만 켜고 끄는 색을 먼저 적용하고, 빨강은 한 번 켜면 최소 3초(`BEACON_MIN_ON_SECONDS`) 유지한다(그동안 노랑·초록은 켜지 않음). 시작·종료(SIGTERM)·보드 재연결 때 모두 끄고, 중앙에 10초 넘게 연결하지 못하면 모두 끈다. 보드가 REPL(`>>>`)에 있으면 소프트 리셋으로 `main.py`를 다시 실행한다(후보가 하나이거나 경광등으로 확인한 일련번호일 때만, 다른 Pico는 리셋하지 않음). 워커가 비정상 종료(SIGKILL 등)하면 켜진 채로 남을 수 있다(보드에 자체 타임아웃 없음). 빨강이 실제로 켜져 있는 동안만 경보음 `BEACON_SOUND`(기본 `sound/alarm_3.mp3`, 빈 값이면 끔, 파일은 Git 제외)를 중앙 Mac 스피커로 `afplay` 반복 재생하고(재생 사이 `BEACON_SOUND_GAP_SECONDS` 기본 1초), 빨강이 꺼지거나 보드 연결이 끊기면 바로 멈춘다. 노랑·초록은 소리가 없다(2026-11-10).

### 관제실 경광등 색: IoT signalLight (2026-11-08, V44)

IoT(Jetson)는 카메라 침입과 라이다 엣지노드 stage를 합친 관제실 경광등 색을 heartbeat 선택 필드 `signalLight`로 보낸다. 색 판정 규칙(사용자 결정 2026-11-07·08)은 IoT `app/signal_light.py`가 맡는다: 빨강은 카메라 비작업자 침입, 노랑은 라이다 stage 1·2(1m 이내, 단 카메라가 판정 중이고 화면 속 사람이 모두 작업자면 초록)와 판정 불가(라이다·카메라 UNKNOWN, 입력 소스 없음), 그 밖(stage 3·감지 없음)은 초록이고 모든 소스 중 가장 높은 색(빨강 > 노랑 > 초록)이다. 색이 바뀌면 IoT는 5초 주기를 기다리지 않고 최소 1초 간격으로 heartbeat를 앞당긴다. `intrusionStates`와 침입 이벤트는 그대로 보낸다.

```json
"signalLight": {
  "color": "YELLOW",
  "workersOnly": false,
  "reason": null,
  "sources": [
    {"type": "INTRUSION", "id": "usb-0", "state": "CLEAR", "color": "GREEN"},
    {"type": "LIDAR", "id": "2", "state": "DANGER", "color": "YELLOW", "stage": 1, "directionDeg": 135, "distanceMm": 420}
  ]
}
```

| 필드 | 형식 | 의미 |
|---|---|---|
| `color` | 필수, `GREEN`·`YELLOW`·`RED` | IoT가 합친 색 |
| `workersOnly` | 선택 boolean | 카메라 화면의 사람이 모두 작업자라 라이다 노랑을 초록으로 본 경우 true |
| `reason` | 선택, `""` 또는 `[A-Z_]{1,40}` | 소스가 없을 때 등 사유(예: `NO_SOURCE`). 빈 문자열은 `null`로 정규화한다. `FALL_IN_ZONE`(2026-11-10): 쓰러진 사람 박스가 감시 영역과 2% 이상 겹쳐 IoT가 `RED`로 정한 경우. 쓰러짐은 별도 소스 항목 없이 색과 이 사유로만 오거나 `FALL` 소스와 함께 올 수 있다 |
| `sources[]` | 선택, 최대 32개 | 소스별 값. `type` `INTRUSION`(id=카메라)·`LIDAR`(id=노드 번호)·`FALL`(id=카메라, 선택), `id` 최대 64자, `state` `[A-Z_]{1,16}`(라이다 `NONE`·`DANGER`·`CAUTION`·`SAFE`·`UNKNOWN`, 카메라 `INTRUSION`·`CLEAR`·`UNKNOWN`), `color`, `stage` 0~3(1=50cm 이하, 2=1m 이하, 3=2m 이하, 숫자가 작을수록 가깝다), `directionDeg` 0~360, `distanceMm` 0~100000 |

잘못된 값은 400 `INVALID_REQUEST`(heartbeat 전체가 저장되지 않으며 서버 경고 로그에 필드·사유를 남긴다). 생략하면 이전 보고를 건드리지 않고, 30초 넘게 새 보고가 없거나 장치가 오프라인이면 그 장치 색을 쓰지 않는다. 중앙 저장은 `device_signal_lights`(장치당 1행, 같은 색과 같은 `reason`이 이어지면 `since` 유지, 색 또는 `reason`이 바뀌면 `since` 갱신 및 서버 로그 기록)다.

중앙 경광등 결정(Spring `IntrusionService.desired`):

| 순서 | 색 | 조건 |
|---|---|---|
| 1 | 빨강 | 기존 침입 이벤트·`intrusionStates` 규칙의 열린 침입, 또는 장치 색 `RED`(원인 `eventId` null, 카메라는 빨강 `INTRUSION` 소스 id). 빨강이 제외 카메라(`BEACON_EXCLUDE_CAMERAS`) 침입 소스에서만 왔으면 나머지 소스 중 가장 높은 색으로 낮춘다. 단 `reason` `FALL_IN_ZONE`이면 낮추지 않는다(쓰러짐은 카메라를 알 수 없어 제외 카메라 규칙을 적용하지 못한다) |
| 2 | 노랑 | 장치 색 `YELLOW`. 노랑이 판정 불가 카메라·라이다 소스(`INTRUSION`·`LIDAR`의 `UNKNOWN`, 라이다는 2026-12-16 스마트콘 미연결도 초록으로 인정)에서만 왔으면 나머지 소스 중 가장 높은 색으로 낮춘다(2026-11-10, IoT 카메라 교체 때마다 잠깐 UNKNOWN). `intrusionStates` `UNKNOWN`도 노랑으로 보지 않는다 |
| 3 | 초록 | 위가 없을 때 항상(기본 색, 감시 중인 장치가 없거나 관리자가 끈 원인이 남아 있어도 초록, 2026-12-01) |
| - | 모두 끔 | 경광등 워커 시작·종료·보드 재연결 순간, 중앙에 10초 넘게 연결하지 못할 때(워커 규칙) |

여러 장치는 가장 높은 색 하나로 합친다. `signalLight`를 보내는 장치는 카메라 감시가 멈춰도(`runtimeStatus`가 RUNNING이 아니어도) 장치 색을 쓴다(라이다는 따로 판정되고, 판정 불가는 IoT가 노랑으로 보낸다). 관리자 끄기는 장치 색의 `since`가 끈 시각 이전이면 그 색을 무시하고, 색이 바뀌었다 다시 오면 다시 켠다.

`causes[].kind`(2026-11-10): `INTRUSION`(카메라 비작업자 침입), `FALL`(`FALL_IN_ZONE`, 장치 단위·`cameraId` 빈 값, 첫 원인으로 둔다), `LIDAR`(빨강 라이다 소스, `cameraId`에 노드 번호), `DEVICE`(그 밖의 장치 색 `RED`). 경광등 막대 제목은 첫 원인에 따라 "비작업자 침입"·"감시 영역 안 쓰러짐"·"라이다 근접"·"장치 경고"로 표시하고, `beacon_log` 사유도 같이 남긴다.

`GET /api/beacon`의 `signals[]`: `deviceId`·`deviceName`, `color`(제외 카메라를 반영한 적용 색)·`reported`(IoT가 보낸 색), `workersOnly`, `reason`, `sources[]`, `since`, `reportedAt`, `silenced`. 통합 관제 상단 경광등 막대는 세 색 램프와 노랑 원인, 라이다 노드별 stage·거리·방향을 표시한다.

한계: 라이다와 카메라 좌표는 맞추지 않았다. 노드는 라이다가 멈춰도 HEARTBEAT를 보내므로 라이다 고장이 초록으로 보일 수 있다(IoT 보고). 관제실 깜빡임·소리는 정하지 않았다(화면 램프만 빨강 깜빡임).

클립: 화면은 `GET /api/clips`로 `at=startedAt`, `before=3`, `after=min(117, 침입 길이+5)`(종료 기록이 없으면 20초)를 요청한다. 송출 녹화가 없는 구간(송출하지 않았거나 30일 보존 경과)은 404로 "녹화 없음"을 표시한다.

### 쓰러짐 이벤트 (2026-10-10, V38)

현장 장치가 포즈 모델과 규칙으로 쓰러짐을 판정한다. 규칙과 검증은 `docs/FALL_DETECTION.md`, 참고 구현은 `scripts/fall_rules.py`에 있다.

- 유형 `FALL_START`(쓰러짐 확정)·`FALL_END`(일어남 또는 사라짐)를 추가했다. 쓰러짐은 카메라 전체 판정이므로 `zoneId`를 생략할 수 있다. 생략하거나 공백이면 빈 문자열로 저장한다. 침입 유형은 여전히 zoneId가 필수이며, 없으면 400 `INVALID_REQUEST`다. `objectCount`는 쓰러진 사람 수다.
- 원본 사진 연결: `FALL_START`의 `eventId`와 **같은 UUID를 batchId로** 써서 프레임 1개짜리 탐지 배치(`POST /api/iot/detections`, `startedAt=at`, `endedAt=at+1ms`, 사람 박스 포함)를 보낸다. 이어서 같은 batchId·`at`으로 오버레이 없는 원본 1장(`POST /api/iot/detection-snapshots`)을 보낸다. 순서는 이벤트 → 배치 → 원본이며, 배치와 원본의 재시도 규칙은 탐지 원본 프레임 절을 따른다.
- 중앙은 이 구간을 다른 구간보다 먼저 Gemma 장면 판정(`segment-v6`, `fallen` 집계)에 넣는다. 판정 결과가 이벤트의 2차 확인이 된다.
- `FALL_END`는 시작 이벤트와 연결하지 않는다. 같은 장치·카메라·시각으로 맞춰 본다.

관리 API(관리자 세션, 쓰기는 CSRF):

| API | 동작 |
|---|---|
| `GET /api/events` | 각 항목에 아래 필드를 더했다. `type` 필터에 `FALL_START`·`FALL_END`를 쓸 수 있다. `intrusionOnly=true`면 침입 이벤트만 돌려준다(통합 관제 화면이 사용, 2026-10-12) |
| `GET /api/alerts/falls` | 관리자가 확인하지 않은 최근 24시간 `FALL_START` 배열(최신순, 최대 20건). 항목 형식은 이벤트와 같다. 2026-10-12부터 화면에서 쓰지 않는다 |
| `POST /api/events/{eventId}/ack` | 쓰러짐 알림 확인. 성공하면 200과 갱신된 이벤트를 돌려준다. 다시 확인해도 첫 기록을 유지한다. 쓰러짐이 아닌 이벤트는 400 `NOT_FALL_EVENT`, 없는 이벤트는 404 `EVENT_NOT_FOUND`, UUID 형식 오류는 400, CSRF가 없으면 403 |

| 이벤트 필드 | 의미 |
|---|---|
| `fallCheck` | `FALL_START`만 값이 있다(나머지는 null). `PENDING`(배치·원본 대기 또는 분석 중), `CONFIRMED`(Gemma `fallen>0`), `NOT_CONFIRMED`(분석은 끝났지만 쓰러진 사람 없음, 오경보 가능), `UNAVAILABLE`(어두움 등으로 생략되었거나 실패) |
| `fallen`·`checkSummary` | Gemma 쓰러짐 수와 장면 요약(`FALL_START`만) |
| `hasThumbnail` | 대표 이미지 여부. 이미지는 `GET /api/observations/{eventId}/thumbnail`로 받는다 |
| `ackedAt`·`ackedBy` | 관리자 확인 시각과 계정(없으면 null) |

## 관리 조회

관리자 세션이 필요합니다. 응답에 토큰·비밀번호 해시가 포함되지 않습니다.

- `GET /api/devices`: 배열. 각 항목은 `deviceId`, `name`, `modelName`, `runtimeStatus`, `lastSeenAt`, `registeredAt`, `online`과 감시·진단 필드(위 장치 진단 절).
- `GET /api/devices/{deviceId}/cameras`: 카메라 ID, 표시명, 송출 상태, 송출 해상도·FPS, 마지막 송출 시각, 원본 `sourceWidth`·`sourceHeight`·`sourceDevice`(V35, IoT 미보고면 null).
- `GET /api/devices/{deviceId}/cameras/{cameraId}/sources`: 아래 카메라 원본 절. 없는 카메라 404.
- `POST /api/devices/{deviceId}/cameras/{cameraId}/view-session`: 관리자 세션+CSRF 필요. 정확한 카메라 경로만 읽을 수 있는 5분짜리 토큰과 WHEP URL 반환.
- `GET /api/events`: `{items: [...], total, page, size}`.
- 선택 필터: `deviceId`, `type`, `from`, `to` (발생 시각 기준, 양 끝 포함). `type`은 `INTRUSION_START`·`INTRUSION_END`·`FALL_START`·`FALL_END`. `intrusionOnly`(기본 false)가 true면 침입 시작·종료만 조회한다.
- `page`는 0부터(최대 1,000,000), `size`는 1~100(기본 20).
- 이벤트는 `occurredAt DESC, eventId DESC` 고정 정렬. 각 항목은 입력 필드와 중앙 생성 `receivedAt`을 포함합니다.
- `GET /api/health`: 익명 200 `{"status":"UP"}`. API 프로세스 생존 확인용이며 DB 실시간 진단용은 아닙니다.
- `GET /api/training/progress`: 관리자 세션 필요. 로컬 학습 작업이 설정되지 않았으면 `{"available":false}`를 반환합니다. 설정된 경우 가장 최근 실행의 이름, 단계, 상태, 처리 수, 갱신 시각, 완료 단계를 반환합니다. 작업 경로와 비밀값은 반환하지 않습니다.

### POST /api/iot/cameras/status

장치 Bearer 인증이 필요하며 본문의 `deviceId`는 인증 장치와 같아야 합니다.

```json
{"deviceId":"iot-jetson-001","cameraId":"usb-0","displayName":"현장 웹캠","streamStatus":"STREAMING","width":640,"height":480,"fps":5.0,"lastError":null}
```

`streamStatus`는 `STARTING`, `STREAMING`, `OFFLINE`, `ERROR` 중 하나입니다. 영상 publish는 `devices/{deviceId}/{cameraId}` 경로만 허용하며 중앙 장치 토큰을 MediaMTX 외부 인증에서 다시 검증합니다.

`width`·`height`·`fps`는 **송출 해상도**입니다. 카메라 장치의 원본과 다를 수 있습니다.

### 카메라 원본 장치·해상도 (2026-10-08, V35)

같은 `cameraId`(`usb-0`)에 다른 웹캠을 꽂으면 원본 크기·비율이 바뀝니다(Insta360 16:9 → FHD Camera 4:3). 원본을 송출 해상도와 따로 받습니다.

- `cameras/status` 선택 필드: `sourceWidth`·`sourceHeight`(1~16384, **둘 다 보내거나 둘 다 생략**, 한쪽만이면 400), `sourceDevice`(장치 이름, 최대 120자, 예: V4L2 카드 이름 `FHD Camera`).
- 예: `{"deviceId":"iot-jetson-001","cameraId":"usb-0","displayName":"현장 웹캠","streamStatus":"STREAMING","width":640,"height":480,"fps":5.0,"sourceWidth":640,"sourceHeight":480,"sourceDevice":"FHD Camera"}`
- `sourceWidth`·`sourceHeight`는 워커가 실제로 받는 프레임 크기(추론 입력 `frame_width`×`frame_height`)입니다. 장치 최대 해상도가 아닙니다.
- 원본 필드를 생략하면(이전 IoT) 중앙은 마지막 보고값을 지우지 않습니다. 장치를 떼어도 마지막 값이 남습니다.
- 원본 값(크기·이름)이 직전 이력과 다르면 `camera_source_history`에 새 행을 만들고, 같으면 `lastSeenAt`만 갱신합니다.

`GET /api/devices/{deviceId}/cameras/{cameraId}/sources` (관리자 세션):

```json
{"reported":[{"sourceWidth":640,"sourceHeight":480,"sourceDevice":"FHD Camera","firstSeenAt":"…","lastSeenAt":"…"}],
 "snapshots":[{"width":768,"height":576,"count":120,"firstAt":"…","lastAt":"…"},{"width":768,"height":432,"count":80,"firstAt":"…","lastAt":"…"}],
 "samples":[…]}
```

- `reported`: 원본 보고 이력, 최근 10개.
- `snapshots`: 탐지 원본 프레임(긴 변 768px 축소본) 크기가 연속으로 같았던 구간, 촬영 시각 기준 최근 10개. 원본 필드를 보고하지 않는 IoT에서도 크기가 바뀐 시점을 웹캠 교체 시점으로 볼 수 있습니다. 사람이 감지될 때만 사진이 오므로 대략적인 시점입니다.
- `samples`: 학습용 수집 이미지(`training_samples`) 크기 구간, 같은 형식.
- 박스 좌표는 0~1 정규 좌표라 장치가 바뀌어도 그대로 씁니다. 화면에는 각 사진의 실제 크기 비율로 그립니다.

## 시청 중에만 송출: 송출 임대 (2026-10-04, V27)

유심 회선의 데이터 사용을 줄이기 위해 관리자가 `카메라 보기`를 열어 둔 동안에만 IoT가 송출한다. 중앙은 IoT에 접속하지 않고 heartbeat 응답 `streamRequest`로만 요청을 전달한다. 송출 경로·인증(RTMP publish, 장치 토큰)은 바뀌지 않는다.

### 관리자 API (관리자 세션+CSRF)

| API | 역할 |
|---|---|
| `POST /api/devices/{deviceId}/cameras/{cameraId}/stream-lease` | 본문 `{"viewerId":"UUID"}`. 임대 생성·연장. 응답 200 `{"cameraId","requestId","expiresAt"}` |
| `DELETE /api/devices/{deviceId}/cameras/{cameraId}/stream-lease?viewerId=UUID` | 이 시청자만 해제. 204. 남은 시청자가 없으면 임대 삭제 |

- 요청서의 `/api/admin/...` 대신 기존 관리 API 규칙(`/api/devices/...`, 관리자 세션 필수)을 따랐다.
- `viewerId`는 화면이 창(대화상자)마다 만드는 UUID다. 시청자 키는 (관리자, viewerId)이므로 관리자 두 명 또는 같은 관리자의 두 창이 동시에 봐도 한쪽이 나가면 다른 쪽 시청은 유지된다.
- 장치·카메라 임대는 하나로 합친다. 만료는 유효한 시청자 만료 중 가장 늦은 값이다. `requestId`는 임대를 새로 만들 때(처음 또는 만료·해제 뒤)만 바뀌고 연장 때는 유지된다.
- 임대 길이 기본 60초(`STREAM_LEASE_TTL_SECONDS`). 같은 시청자가 10초(`STREAM_LEASE_MIN_EXTEND_SECONDS`) 안에 다시 요청하면 연장하지 않고 현재 임대를 그대로 돌려준다(오류 아님).
- 등록되지 않은 장치·카메라는 404 `CAMERA_NOT_FOUND`, `viewerId` 형식 오류 400, 미인증 401, CSRF 누락 403. 장치 오프라인이어도 임대는 만들 수 있다(다음 heartbeat부터 전달).
- 만료된 임대는 heartbeat 응답에서 즉시 빠지고, 60초마다 정리한다.

### heartbeat 응답 `streamRequest`

```json
{"accepted":true,"monitoring":null,"deployment":null,"restart":null,"logRequest":null,
 "streamRequest":{"cameraId":"test-video-0","requestId":"UUID","expiresAt":"2026-10-04T07:30:00Z"}}
```

- 유효한 임대가 없으면 `null`이다. 키는 항상 있다. 기존 필드는 바뀌지 않는다.
- 한 장치에 임대가 여러 개면 가장 최근에 **새로 만든** 임대 하나만 보낸다(연장으로 대상이 바뀌지 않게 `createdAt` 기준).
- `expiresAt`은 UTC ISO 8601이다. 화면이 30초마다 연장하므로 시청 중에는 heartbeat마다 늦춰진 값이 온다.

### IoT 동작(IoT 구현, 중앙은 참고)

- IoT 화면 수동 송출 또는 유효한 `streamRequest` 중 하나라도 있으면 송출하고, `expiresAt`이 지나면 다음 heartbeat 전이라도 끈다.
- 감시 중지(PAUSE) 중, IoT 화면에서 송출을 끈 뒤 일정 시간, 하루 송출 상한 도달 시에는 임대가 있어도 송출하지 않는다. 상한 사유는 카메라 상태 `lastError`로 보고한다.
- IoT에 없는 `cameraId`나 형식이 틀린 `streamRequest`는 무시한다.

### 관리자 화면 동작

- 창을 열면 임대를 만들고 30초마다 연장한다. 닫기·화면 이탈(`pagehide`)에서 `fetch keepalive` DELETE로 해제한다. 해제가 실패해도 60초 뒤 만료된다.
- 탭이 1분 넘게 숨겨져 있으면 연장을 멈추고, 다시 보이면 임대를 새로 잡는다.
- 1초마다 장치·카메라 상태를 확인하며 연결을 시도한다. `view-session`은 카메라 상태가 `STREAMING`이거나, IoT 보고 전이라도 MediaMTX 제어 API(`MEDIA_API_URL`, 기본 `http://127.0.0.1:9997`)에서 경로가 준비됐으면 발급한다.
- 표시: 송출 중 / 연결 중(10초까지 "현장 장치 연결 중(최대 10초)", 30초 뒤 카메라 `lastError` 표시) / 송출 안 함(OFFLINE·장치 오프라인) / 오류(ERROR) / 감시 중지됨(마지막 감시 명령 PAUSE이고 `runtimeStatus`가 RUNNING이 아님). 테스트 영상 카메라(`test-video-*` 또는 표시명에 "시뮬레이션")는 시뮬레이션 배지를 붙인다.

## 송출 영상 검색: 송출 녹화 색인 (2026-10-04, V28)

장치 송출(`devices/{deviceId}/{cameraId}`)도 영상 검색 대상이다. 2026-10-04 V29부터 장치가 탐지 배치를 직접 보내는 카메라는 녹화만 등록하고(아래 `iot-active`), 그 밖의 카메라는 중앙이 송출 녹화에서 직접 탐지한다.

| 단계 | 담당 | 내용 |
|---|---|---|
| 녹화 | MediaMTX | 장치 경로만 fMP4 1분 분할 녹화(`media/mediamtx.yml`, dev.py가 `MTX_PATHDEFAULTS_RECORDPATH=.artifacts/local-dev/stream-recordings/...`). 파일 이름이 분할 시작 시각(중앙 지역 시각). MediaMTX 사본은 24시간 뒤 삭제 |
| 색인 | `ai-worker/stream_indexer.py`(dev.py `indexer`) | 10초마다 완료된 분할을 찾는다. 마지막 분할은 MediaMTX에서 경로가 준비 상태가 아니고 15초 동안 쓰이지 않았을 때 완료로 본다 |
| 원본 녹화 | `POST /internal/ai/recordings` `source=STREAM` | 길이 = `min(디코딩 프레임 수/fps, 다음 분할 시작 − 이번 시작)`. 송출 시작 직후 프레임이 몰려 들어와 프레임 기준 길이가 실제보다 약 2초 길었던 것을 자른다 |
| 재탐지 여부 | `GET /internal/ai/detections/iot-active` | 최근 24시간 안에 장치 배치(`IOT`)가 있는 카메라는 YOLO 없이 프레임 수만 세어 녹화만 등록한다. 같은 시간대에 탐지가 두 벌 생기지 않게 하기 위해서다 |
| 탐지 배치 | `POST /internal/ai/detections`(워커 Bearer) | 기준 모델 YOLO+ByteTrack(`scripts/simulate-video-iot.py`의 `analyze`) 5fps, 분할 안의 10초 창. batchId = UUIDv5(분할 파일·창 번호). 본문·검증·중복 처리는 `POST /api/iot/detections`와 같고 `deviceId`는 본문 값(등록 장치여야 함) |
| 구간 분석·검색 | 기존 | 탐지 배치 저장과 같은 트랜잭션에서 구간 분석 작업 등록 → `observer.py` → `/video-search` |

- `POST /internal/ai/recordings`에 선택 필드 `source`(`FILE` 기본, `STREAM`)를 추가했다. 그 밖의 값은 400 `INVALID_SOURCE`.
- 처리 기록은 `.artifacts/local-dev/stream-indexer.json`이다. 다시 처리해도 녹화(같은 시작·파일)와 batchId가 같아 늘지 않는다. 실패는 분할당 3회까지 재시도한다. 단, 탐지 규칙을 바꾼 뒤 다시 처리하면 같은 batchId에 다른 내용이라 409가 되므로 기존 배치를 지우고 처리한다.
- 컷 판정(2026-10-04 보강): 히스토그램 거리 > 0.35 또는 (> 0.15 그리고 64×36 회색조 평균 절대차 > 40). 색 분포가 비슷한 공항 송출 영상의 즉시 전환(거리 0.16~0.21, 화소 차이 약 62)을 잡는다. 교차 전환(디졸브)은 잡지 못한다. 공사 현장 테스트 영상은 컷 26 → 28개(추가 2개는 사람이 실제 전환으로 확인).
- 녹화 시작 시각은 분할 파일 이름 시각(중앙 수신 기준)에서 `STREAM_LATENCY_SECONDS`(색인 워커 환경변수, 기본 0)를 뺀 값이다. 장치 배치 시각(촬영 시각)과 재생 위치를 맞추는 보정이며 실제 송출 지연은 장치 배치가 들어온 뒤 측정해 정한다(미측정).
- 장치 배치로 전환되는 순간 이미 중앙이 탐지한 시간대에 장치 배치가 늦게 도착하면 같은 시간대 구간이 두 벌 생길 수 있다(처리하지 않음).
- 한계: 중앙이 직접 탐지하는 카메라는 IoT가 그린 탐지 박스·라벨·`TEST VIDEO (SIMULATION)` 배너 위에서 다시 탐지·Gemma 판정을 한다(Gemma가 화면의 라벨 글자를 근거로 삼을 수 있음, 프롬프트 `segment-v4-overlay`로 완화만 함). IoT 송출은 2026-10-04부터 중지 버튼을 누르기 전까지 계속된다(IoT 변경, 송출 임대와의 관계는 미확인). 중앙 녹화 사본(`MEDIA_ROOT/recordings`)의 보존 기한은 아직 없다. Docker 구성의 녹화 경로·색인 워커는 미검증이다.

## 오류

API 오류 형식은 `{"error":"CODE"}`입니다. Nginx 자체 오류(429,502 등)는 다른 형식일 수 있습니다.

| 상태 | 코드 / 의미 |
|---|---|
| 400 | INVALID_REQUEST, INVALID_DATE_RANGE, FUTURE_EVENT |
| 401 | UNAUTHORIZED, INVALID_CREDENTIALS |
| 403 | FORBIDDEN (CSRF·권한), DEVICE_MISMATCH |
| 409 | DEVICE_NOT_REGISTERED, EVENT_ID_CONFLICT, DEVICE_OFFLINE, LOG_REQUEST_MISMATCH |

통신 장애·5xx·429는 동일 UUID로 백오프 후 재시도합니다. 인증·입력 오류는 큐를 보존하고 설정을 수정합니다.

## 이미지 수집·자동 라벨링

| API | 동작 |
|---|---|
| POST `/api/iot/training-samples` | 장치 Bearer, multipart `file`, `deviceId`, `cameraId`, `capturedAt`, `title`; JPEG/PNG 최대 10 MiB, 각 변 최소 32px·총 2천만 픽셀 이하. 촬영 시각은 서버보다 5분 초과 미래 불가. 정상·중복 모두 샘플 반환 |
| GET `/api/training/stats` | 수집 상태·작업 집계; `labeled`, `autoQueued`, `autoRunning` 포함 |
| GET `/api/training/samples` | `page`, `deviceId`, `status`, `cameraId`, `size`(`768x576` 형식, 이미지 가로×세로) 필터; `{items,total,page,size}`, 페이지당 40개 |
| GET `/api/training/samples/sizes` | 선택 `deviceId`, `status`. 장치·카메라·이미지 크기별 `{deviceId,cameraId,width,height,count,firstAt,lastAt}` 배열(최대 100). 같은 카메라의 웹캠 교체 전후 이미지를 나눠 보는 용도 |
| GET `/api/training/samples/{id}` | 이미지 메타데이터·최신 결과 |
| GET `/api/training/samples/{id}/image` | 관리자 인증 JPEG |
| GET `/api/training/label-jobs` | `page`, 선택 `sampleId`로 작업 이력 조회 |
| POST `/api/training/samples/{id}/retry-label` | 세션+CSRF, NEW이며 대기·실행 작업이 없을 때 202; 그 외 409 |
| POST `/api/training/samples/{id}/review` | 과거 검토 API는 유지; 세션+CSRF와 `{revision,status,result}` 필요. 현재 화면에는 검토 UI 없음 |

- 이미지 레코드와 `AUTO_LABEL` 작업은 같은 DB 트랜잭션으로 등록한다. 중복 수신은 새 작업을 추가하지 않는다.
- 새 자동 작업은 Gemma 설명·태그를 저장하고 `LABELED`로 완료한다. 조회 상태는 `NEW`, `REVIEW`, `APPROVED`, `EXCLUDED`, `LABELED`다.
- 작업 `kind`의 `ANALYSIS`는 이전 수동 분석 이력, `AUTO_LABEL`은 현재 Gemma 자동 처리다.
- `result.boxes`는 null 또는 빈 배열만 허용한다. 비어 있지 않은 작업 완료 결과는 409 `BOX_LABELING_DISABLED`다.
- POST `/api/training/analysis-jobs`, `/api/training/label-jobs`, `/api/training/samples`, `/api/training/references`는 제거했다.
- 자동 완료는 사람 승인으로 기록하지 않는다. 과거 REVIEW·APPROVED와 검토 이력은 보존한다.

## 관리자 수동 입력 (2026-09-27)

사용자는 IoT 수집 외에 이미지·영상 파일·유튜브 링크를 직접 올릴 수 있다. 올린 이미지·추출 프레임은 IoT 이미지와 같은 `AUTO_LABEL` 대기열에 들어가며 이후 자동 라벨링·주기 트리거·수동 학습·배포 흐름은 같다. 모두 관리자 세션+CSRF가 필요하다.

| API | 동작 |
|---|---|
| POST `/api/training/uploads` | multipart `files` 1~20개. JPEG/PNG 장당 10 MiB, 검증 기준은 IoT 이미지와 같다. 샘플 배열 반환. 같은 정규화 이미지를 다시 올리면 기존 샘플을 반환하고 새 작업을 만들지 않는다 |
| POST `/api/training/imports/video` | multipart `file`(MP4·MOV·M4V·WebM·MKV·AVI, 최대 500 MiB, 파일 머리글 검사), 선택 `title`, `intervalSeconds`(0.5~60, 기본 2), `maxFrames`(1~200, 기본 60). 202와 가져오기 작업 반환 |
| POST `/api/training/imports/youtube` | JSON `{url, title?, intervalSeconds, maxFrames}`. `youtube.com/watch?v=`, `youtu.be/`, `youtube.com/shorts/`만 허용하고 `https://www.youtube.com/watch?v=<11자 ID>`로 정규화해 저장한다. 202 |
| GET `/api/training/imports` | 최근 20개 `{id,kind,source,title,intervalSeconds,maxFrames,status,frames,error,createdAt,finishedAt}`. `leaseToken`은 항상 null |

- 샘플 응답에 `source`(`IOT`·`UPLOAD`·`VIDEO_FILE`·`YOUTUBE`)와 `importId`를 추가했다. 수동 입력 샘플의 `deviceId`·`cameraId`·`capturedAt`은 null이다.
- 가져오기 상태: `QUEUED` → `RUNNING` → `COMPLETED` 또는 `FAILED`. 실패 전까지 저장한 프레임은 유지한다. 처리 후 원본 영상은 삭제한다.
- 오류 코드: `INVALID_FILE_COUNT`, `INVALID_IMAGE`, `INVALID_IMAGE_SIZE`, `UNSUPPORTED_VIDEO`, `INVALID_VIDEO_SIZE`, `INVALID_YOUTUBE_URL`, `INVALID_IMPORT_OPTIONS`(400), `FILE_TOO_LARGE`(413).
- 워커 내부 경로(Bearer·leaseToken): `/internal/ai/imports/claim`, `/{id}/heartbeat`, GET `/{id}/video`, multipart `/{id}/frames`(`leaseToken`, `positionSeconds`, `file`), `/{id}/complete`, `/{id}/fail`. 같은 작업의 동일 프레임은 한 번만 저장하고 `maxFrames` 초과는 409 `FRAME_LIMIT`다.

## 내부 연결

외부 프록시에 `/internal/**`를 공개하지 않는다. 워커는 loopback 8201에서 전용 Bearer로 `/internal/ai/jobs/claim`, `/jobs/{id}/heartbeat`, `/jobs/{id}/complete`, `/jobs/{id}/fail`을 호출한다. 뒤의 세 경로도 `/internal/ai` 접두사를 사용하며 작업별 leaseToken이 필요하다. 이미지 조회는 `/internal/ai/samples/{id}/image`다.

MediaMTX는 POST `/internal/media/auth` 콜백으로 장치 publish 또는 관리자 read 자격 증명을 검증한다. 이 경로는 워커 Bearer 경로와 분리한다.

## YOLO·Gemma 데이터셋·학습·평가 (2026-09-27)

아래 관리자 쓰기는 세션과 CSRF가 필요하다. 오류는 기존 JSON `error` 형식을 사용한다.

| API | 입력·결과 |
|---|---|
| GET /api/training/runs | 최근 40개 실행. id, name, state, summary(JSON 문자열), automation(JSON 문자열 또는 null), createdAt, updatedAt. 이미지 원본·전체 분석 스냅샷은 목록에 포함하지 않는다. |
| POST /api/training/runs | `{name, sampleIds, confidence, auto?}`. 이름 최대 100자, 중복 없는 LABELED 이미지 1~40장, confidence 0.5~0.95. PREPARING 상태로 202 반환. `auto: {epochs: 1~100, deviceId?}`를 주면 아래 자동 진행을 적용한다. |
| GET /api/training/runs/{id} | 실행 요약 조회 |
| POST /api/training/runs/{id}/train | `{epochs: 1~100}`. DATASET_READY에서만 TRAINING으로 전이. |
| POST /api/training/runs/{id}/evaluate | TRAINED에서만 EVALUATING으로 전이. 기준·후보 모델을 같은 test에서 평가. |
| POST /api/training/runs/{id}/release | EVALUATED 실행을 SHA-256 확인 후 후보 등록. 평가 점수(기준 대비 mAP)로 등록을 막지 않는다(2026-10-22, 이전 `EVALUATION_REJECTED`·`?override=true`·summary `releaseOverride` 제거). `release/model.pt`가 없으면 `model.json` weights를 해시 확인 후 복사한다. |
| GET /api/training/models | 등록된 후보 최대 100개. id, sha256, sizeBytes, createdAt, name(기본 모델 라벨·파이프라인 또는 실행 이름), source(BASE·MANUAL·AUTO), candidateMap·baselineMap(평가 test mAP50–95, BASE는 평가 기준으로 쓰인 최근 값). |
| GET /api/training/deployments | 최근 배포 요청 40개 |
| POST /api/training/deployments/{id}/cancel | 적용 전 배포 요청 취소(CANCELED) |
| POST /api/training/models/base | 설정한 현장 기본 모델(`BASE_MODEL_PATH`)을 BASE 후보로 등록. 해시가 장치 보고값·평가 기준 모델과 같아야 하며(아니면 409 `BASE_HASH_UNVERIFIED`), 같은 해시면 기존 후보 반환 |
| GET /api/training/device-policies | 장치별 `{policy, latestDeployment, drift}`. policy는 deviceId, name, modelName, activeSha256, online, mode, pinnedModelId, pinnedSha256, note, updatedBy, updatedAt |
| POST /api/training/device-policies/{deviceId} | `{mode: AUTO\|PINNED, modelId?, note?}`. 결과 `{deviceId, mode, pinnedModelId, deployment: REQUESTED\|IN_PROGRESS\|ALREADY_ACTIVE\|NONE, deploymentId}` |
| GET /api/training/device-policies/{deviceId}/history | 정책 변경 이력 최근 20개 |
| POST /api/training/deployments | `{modelId, deviceId}`. 등록된 장치별 활성 요청 하나만 허용. 202 반환. |

학습 작업 상태는 PREPARING → DATASET_READY → TRAINING → TRAINED → EVALUATING → EVALUATED다. 워커 실패나 임대 만료 시 FAILED로 끝나며 새 실행으로 다시 구성한다. 다른 작업이 활성 상태면 409 TRAINING_BUSY, 단계 불일치는 409 RUN_STATE_CONFLICT다. 데이터셋 생성은 실패한 이미지에 허위 박스나 빈 배경 라벨을 만들지 않고 제외한다.

### 자동 진행 (2026-09-27 저녁)

`auto`가 있는 실행은 PREPARE 완료 시 TRAIN(`auto.epochs`), TRAIN 완료 시 EVALUATE를 같은 트랜잭션에서 등록한다. EVALUATE 완료 후 별도 트랜잭션으로 후보 등록을 시도하고, `deviceId`가 있으면 해당 장치에 배포를 요청한다. 결과는 summary의 `automation`에 기록한다.

| automation 값 | 의미 |
|---|---|
| `{release: "REGISTERED", deployment: "REQUESTED", deploymentId}` | 후보 등록과 PENDING 배포 요청 완료 |
| `{release: "REGISTERED", deployment: "SKIPPED_NO_DEVICE"}` | 장치 미지정으로 후보 등록까지만 진행 |
| `{release: "STOPPED", reason}` | 등록 실패. 예: `MODEL_HASH_MISMATCH`, `MODEL_FILE_MISSING` |
| `{release: "REGISTERED", deployment: "STOPPED", reason}` | 등록 후 배포 요청 거부. 예: `DEPLOYMENT_ACTIVE`, `DEVICE_NOT_REGISTERED` |

어느 단계든 실패하면 기존과 같이 FAILED로 멈춘다. 평가는 기준·후보 점수를 기록하는 참고값이며 등록·배포 요청을 막지 않는다(2026-10-22). 고정(PINNED) 장치에는 자동 배포 요청이 `DEVICE_PINNED`로 막힌다. 중앙이 장치 모델을 직접 교체하지 않는다.

주기 트리거는 `AUTO_PIPELINE_ENABLED=true`일 때만 동작한다. 60초마다 활성 학습 작업이 없고, 이전 실행 스냅샷에 포함된 적 없고 Gemma 태그가 하나 이상인 LABELED 이미지가 `AUTO_PIPELINE_MIN_SAMPLES`(기본 10) 이상이면 최근 최대 40장으로 자동 실행을 만든다. `AUTO_PIPELINE_EPOCHS`(기본 1), `AUTO_PIPELINE_CONFIDENCE`(기본 0.6), `AUTO_PIPELINE_DEVICE_ID`(기본 없음)를 사용한다. 실패한 실행의 이미지도 재사용하지 않아 같은 입력으로 반복 실패하지 않는다.

워커는 기존 `/internal/ai/**` Bearer 인증을 사용한다. `/internal/ai/training/tasks/claim`은 작업 또는 204를 반환하며 `/tasks/{id}/heartbeat`, `/complete`, `/fail`에는 `leaseToken`이 필요하다. complete는 JSON 문자열 `summary`, fail은 최대 500자의 `error`를 받는다. 임대는 120초, 갱신은 20초다. 전체 스냅샷은 내부 `/internal/ai/training/runs/{id}`에서만 제공한다.

## IoT 모델 배포 계약 (2026-09-27)

장치 Bearer 인증을 사용한다. 다른 장치 요청은 404로 차단한다. 장치가 요청하기 전에는 모델을 전송하지 않는다. 배포 알림은 heartbeat 응답으로 전달한다(중앙이 IoT로 접속하지 않음).

- heartbeat 응답의 `deployment`: 이 장치의 미완료 배포(PENDING~APPLYING)가 있으면 아래 desired와 같은 객체, 없거나 취소·종료되면 null. IoT는 별도 CLI 실행 없이 이 값을 보고 배포를 시작·재개한다. 같은 id가 계속 오면 진행 중인 작업을 이어가며 중복 실행하지 않는다.
- `GET /api/iot/deployments/desired`: 미할당이면 204. 할당 시 `{id, modelId, modelName, deviceId, status, sha256, sizeBytes, format:"pt", classes:["person","safety_vest","traffic_cone","hard_hat"], downloadPath}`. `classes`(2026-10-09 변경)는 후보 모델의 실제 클래스 표다. 이전 후보는 4클래스, 이후 학습한 후보는 `["person","safety_vest","traffic_cone","hard_hat","signal_tower","smart_cone"]`(중앙신호등·스마트 콘 추가, 앞 4개 번호 유지)다. IoT는 내려받은 모델의 `names`가 이 표와 같은지 확인한다. `modelName`(2026-09-28 추가)은 모델 현황판과 같은 표시 이름(기본 모델 라벨 → 파이프라인 이름 → 학습 실행 이름, 최대 200자)이며 이름이 없으면 modelId와 같다. IoT는 적용 완료 후 이 값을 heartbeat `modelName`으로 보고한다. 이 필드를 모르는 IoT는 무시해도 된다.
- `GET /api/iot/deployments/{id}/model`: 지정 장치의 미완료 배포 파일. 최대 512 MiB, octet-stream, Content-Length, no-store. 서버에서도 파일 해시를 다시 검사한다.
- `POST /api/iot/deployments/{id}/status`: `{status, activeSha256, message}`. message 최대 500자. 활성 해시는 null 또는 소문자 64자리 SHA-256. 성공 `{accepted:true}`.

정상 전이는 PENDING → DOWNLOADING → VALIDATING → APPLYING → APPLIED다. 비완료 단계에서 FAILED, APPLYING에서 ROLLED_BACK을 허용한다. APPLIED의 activeSha256은 목표 모델과 일치해야 한다. 동일 상태·동일 활성 해시의 재전송은 성공한다. 다른 순서·내용은 409로 차단한다. 완료된 배포는 desired에서 빠지고 파일 재다운로드도 차단된다. 관리자는 적용 전 단계(PENDING·DOWNLOADING·VALIDATING)의 배포를 `POST /api/training/deployments/{id}/cancel`(세션+CSRF)로 CANCELED 처리할 수 있다. 이미 CANCELED면 그대로 성공, APPLYING 이후·종료 상태는 409 `DEPLOYMENT_NOT_CANCELABLE`, 없는 id는 404다. 취소 후 IoT의 desired·파일·상태 보고는 종료 배포와 같이 빠지거나 409로 막힌다(V19). 현장 적용은 IoT의 후보 검증·원자적 전환·복구 코드와 별도 검증해야 한다.

## 학습 파이프라인 (2026-09-27 밤)

관리자 세션+CSRF. 마법사로 만든 파이프라인은 수집 → 자동 라벨링 → 데이터셋 구성까지 5초 주기로 진행하고, 학습 실행(training_runs)을 만든 뒤에는 기존 자동 진행(구성 → 학습 → 평가 → 통과 시 후보 등록)을 따른다. 배포는 목록에서 관리자가 요청한다(기존 `POST /api/training/deployments`).

| API | 동작 |
|---|---|
| GET `/api/training/pipelines` | 최근 30개 `{pipeline, run, release, deployments}` |
| POST `/api/training/pipelines` | `{name, sourceKind: IOT\|UPLOAD\|EXISTING\|ROBOFLOW, source, external:[{id}], options:{baseModel, epochs(1~100), confidence(0.5~0.95)}}` 202. IOT는 `deviceIds`·`targetCount`(1~200)·`includeExisting`, UPLOAD는 업로드 API가 돌려준 `sampleIds`·`importIds`, ROBOFLOW는 `external` 1개 이상(수집·라벨링 없이 데이터셋 단계로 진행, V14) |
| POST `/api/training/pipelines/{id}/cancel` | 수집·라벨링·데이터셋 대기 단계에서만 취소. 그 외 409 `PIPELINE_ALREADY_STARTED` |
| DELETE `/api/training/pipelines/{id}` | 끝난(취소·실패·후보 미등록) 파이프라인과 학습 실행·작업 기록·실행 폴더 삭제, 204. 진행 중 409 `PIPELINE_ACTIVE`, 등록 모델 있음 409 `MODEL_REGISTERED`, 없음 404 `PIPELINE_NOT_FOUND`. 수집·업로드 이미지는 남기며, 지운 실행에 쓰였던 이미지는 다시 미사용으로 집계된다 |
| POST `/api/training/runs/{id}/stop` | 진행 중 실행 중단. 작업을 FAILED로 바꾸면 워커 임대 갱신이 실패해 학습 자식 프로세스를 종료한다. summary에 `stopped:true`. 진행 중이 아니면 409 `RUN_NOT_ACTIVE` |
| GET `/api/training/runs/{id}/metrics` | YOLO `results.csv`의 `{columns, rows}`(에포크별 손실·mAP·정밀도·재현율·학습률). 없으면 빈 배열 |
| GET `/api/training/base-models` | `[{key,label,description,kind,size,map,createdAt}]`. key는 `default`(현장 기본 모델), `yolo26n`·`yolo26m`(사전학습), `release:<id>`(등록 후보). kind `SITE\|PRETRAINED\|RELEASE`, size는 규모·파일 크기, map은 등록 후보의 기준 test mAP50–95(그 외 null) |
| GET·POST `/api/training/external-datasets` | Roboflow Universe `{url}`만 허용(universe.roboflow.com/워크스페이스/프로젝트[/dataset/버전]). 같은 버전 재요청은 기존 항목 반환. 기준 데이터셋에 이미 포함된 construction-site-safety v27은 409 `ALREADY_IN_BASELINE`이며 목록에서도 숨긴다 |

- 파이프라인 단계: `COLLECTING` → `LABELING` → `DATASET` → `RUN`, 실패 `FAILED`, 취소 `CANCELLED`. EXISTING은 이전 실행에 쓰지 않은 태그 있는 LABELED 이미지(최대 200장)를 쓴다.
- 학습 작업은 전역 1개만 실행하므로 다른 학습 중에는 데이터셋 단계에서 기다린다.
- 외부 데이터셋은 워커(`ai-worker/external.py`)가 `scripts/yolo_datasets.py`로 `.artifacts/ai-assets/datasets/roboflow`에 받고 같은 버전은 재사용한다. 키는 중앙 `.env`의 `ROBOFLOW_API_KEY`다. 클래스는 이름으로 자동 매핑한다(부정 클래스 NO-* 제외, person·worker → person, vest → safety_vest, cone → traffic_cone, hat·hardhat·helmet → hard_hat). 선택한 데이터셋은 원본 train·val을 train·val에, 원본 test는 참고 평가용 `ext_test`에 넣는다. 배포 판정 test는 기준 자료만 쓴다. 외부 데이터는 split별 상한(train 기준 train 수·최대 3,000, val 기준 val 수, ext_test 200)까지만 뽑지만, 직접 검토해 등록한 `local:` 데이터셋은 상한에 넣지 않고 전부 포함한다(2026-10-04).
- 외부 데이터 상한: train은 기준 train 수와 3,000장 중 작은 값, val은 기준 val 수, ext_test는 200장. (데이터셋 id, split, 파일명) 해시 순서로 뽑는다.
- 누적 이어학습(2026-09-28): 베이스가 `release:<id>`이고 그 실행의 학습 스냅샷이 남아 있으면, 기준 자료가 아닌 이미지(수집 선별·외부)를 train·val·site_test·ext_test 같은 split으로 이어받는다. 부모도 그 부모를 이어받았으므로 자료가 누적된다. 기준 test는 이어받지 않고 매번 기준 자료에서 넣는다. 이번 실행에 같은 파일명이 이미 있으면 건너뛰고, 이어받은 수는 외부 상한에 포함하지 않는다. 스냅샷이 없는 BASE 후보·`default`·사전학습 베이스는 이어받지 않는다. 준비 summary의 `inherited`(split별 수)·`inheritedFrom`(부모 실행 id)에 기록한다.
- 부분 라벨 보정: 원본에 없는 클래스는 현장 기본 4클래스 모델 박스(신뢰도 0.6 이상)로 채우고, 원본이 라벨한 클래스의 예측은 버린다. 안전모는 원본이 얼굴까지 머리 전체를 감싸는 경우가 있어(hard-hat-workers 기준 박스 높이 약 1.8배), 원본 박스 안에 중심이 있는 기존 모델 안전모 박스로 좌표를 바꾸고 대응 박스가 없으면 이미지를 제외한다. 없는 클래스에 0.25~0.6 박스가 있으면 이미지 전체를 제외한다. 실행 summary의 `externalExcluded`가 제외 수다. 모델이 아예 놓친 객체는 배경으로 남으며 사람 검토는 없다.
- 평가 결과의 `external`은 ext_test 기준 점수·클래스별 mAP50–95다. 채운 클래스 박스가 기존 모델에서 왔으므로 참고용이며 배포 판정에 쓰지 않는다.
- 평가 비교 대상: 베이스가 4클래스 모델이면 그 모델, 사전학습(COCO)이면 현장 기본 모델. 기준 mAP50–95 이상 조건은 그대로다.
- 학습 기본값: 마법사 epoch 100, imgsz 640, batch 8(고정), AdamW lr0 0.0001.
- 수집 이미지 자동 분할: 자동 선별을 통과한 수집 이미지를 묶음(같은 영상 가져오기, 같은 장치·카메라의 10분 구간, 직접 올린 이미지는 한 장씩) 단위로 train/val/test 70/15/15 나눈다. 묶음이 5개 미만이면 모두 train. 현장 test는 `images/site_test`에 따로 두며 배포 판정용 기준 test 82장과 섞지 않는다.
- 현장 test가 10장 이상이면 평가 결과에 `evaluation.site`(기준·후보 mAP, `deltaMap50_95`)를 참고로 기록한다. 라벨이 현장 기본 모델의 박스 초안에서 오므로 기본 모델에 유리하게 나올 수 있고, 배포 판정에는 쓰지 않는다.
- 이름: 파이프라인 이름은 입력받지 않는다(V15). 파이프라인을 만들면(자동 파이프라인 포함) 워커가 다른 대기 작업보다 먼저 Gemma(`gemma4:12b`)로 40자 이내 이름을 추천한다(2026-10-04 변경, 이전에는 학습 종료 후). 입력은 수집 방식·대상 규모·로보플로우 데이터·학습 옵션이며 학습 결과는 없다. 파이프라인은 이름이 정해진 뒤에 그 이름으로 학습 실행을 만들고, 학습 직전 3분(워커 임대 중이면 임대 기한)까지 이름이 없으면 메시지 `Gemma가 모델 이름을 정하는 중`으로 기다린 뒤 서버 규칙 이름으로 진행한다. Gemma 호출이 실패해도 워커가 규칙 이름(예: `Roboflow-Y26n-3ep`, 자동은 `자동-…`)을 쓴다. 워커가 보낸 이름 끝에는 서버가 이름을 정한 날짜(KST)를 `_YYYYMMDD`로 붙인다(2026-10-12, 예: `RoboFlow_yolo26n_v1_20261012`, 이미 8자리 숫자로 끝나면 생략). 서버 규칙 이름 대체 경로에는 붙이지 않는다. 중복이면 ` #2`를 붙인다. 내부 `/internal/ai/pipelines/naming/claim`, `/internal/ai/pipelines/{id}/name`.

## 전역 자동 파이프라인·빈 이미지 삭제 (2026-09-27 밤, V17)

> 2026-10-21 V39로 자동 파이프라인을 바꿨다. 아래 자동 파이프라인 설명(수집 이미지 학습)은 이전 기록이며, 현재 계약은 "자동 파이프라인: 오탐 의심 사진 자동 판별" 절을 따른다. 빈 이미지 삭제는 그대로다.

- 라벨링 완료 결과에 4개 클래스 태그가 하나도 없으면 샘플·라벨링 작업·검토 이력·이미지 파일을 삭제하고 `discarded_samples`에 출처·장치·사유(`NO_OBJECTS`)만 남긴다. 모든 출처에 적용한다. 파일은 커밋 뒤 삭제하며 중간에 멈추면 기동 시 `pending_media_deletions`로 정리한다.
- 자동 파이프라인(설정 1행): 켜짐·실행 시각(KST, 기본 02:00)·최소 장수(기본 50)·epoch(기본 100)·베이스 정책(`LATEST` 최근 등록 후보 이어학습, 없으면 기본 모델 / `DEFAULT`). 매분 확인하며 하루 한 번, 여러 IoT가 보낸 미사용 태그 이미지(source=IOT, 최대 500장)가 최소 장수 이상이고 다른 학습·파이프라인이 없을 때 `sourceKind=AUTO` 파이프라인을 만든다. 부족하면 그날 결과만 기록한다. 기존 `AUTO_PIPELINE_*` 환경변수 트리거는 제거했다.
- GET `/api/training/auto-pipeline`: `{settings, pending, labelingQueued, discardedToday, devices, onlineDevices, nextRunAt, latestPipelineId}`. PUT(세션+CSRF): `{enabled, runAt:"HH:MM", minSamples(1~1000), epochs(1~100), basePolicy}`. POST `/api/training/auto-pipeline/run`: 시각과 무관하게 새 이미지 1장 이상이면 202, 없으면 409 `NO_NEW_IMAGES`, 학습 중이면 409 `TRAINING_BUSY`.
- 새로운 파이프라인 마법사에서는 IoT 수집 선택지를 뺐다(API의 IOT 방식은 호환용으로 유지). IoT는 사람 감지 시에만 전송하도록 iot-server 프로젝트에 인계했다.

## 장치 감시 제어 (2026-09-27 밤, V18)

- POST `/api/devices/{deviceId}/monitoring` (관리자 세션+CSRF): `{"action":"PAUSE"|"RESUME"}` → 갱신된 장치. 없는 장치 404 `DEVICE_NOT_FOUND`. 요청할 때마다 새 commandId를 만든다.
- GET `/api/devices` 항목에 `monitoringAction`, `monitoringRequestedAt`을 추가했다. 화면은 실제 상태를 `runtimeStatus`로 보여 주고, 요청이 2분 안에 반영되지 않으면 "IoT가 요청을 아직 반영하지 않음"으로 표시한다.
- 중앙은 IoT에 직접 접속하지 않는다. IoT 웹 화면(8100)에서 직접 바꾼 상태는 오래된 중앙 명령이 다시 덮어쓰지 않는다(commandId 비교).

## 장치별 배포 정책 (2026-09-28, V20)

관리자 세션+CSRF. 장치마다 정책 하나를 둔다. 정책 행이 없으면 **PINNED(현재 모델 유지)**가 기본이다.

| 정책 | 관리자 배포 요청(`POST /api/training/deployments`) | 자동 파이프라인 배포 |
|---|---|---|
| PINNED, 고정 모델 없음 | 409 `DEVICE_PINNED` | 차단, automation `{deployment:"STOPPED", reason:"DEVICE_PINNED"}` |
| PINNED, 고정 모델 X | X 재배포만 허용, 다른 모델 409 `DEVICE_PINNED` | 차단 |
| AUTO | 허용 | 허용 |

- 정책 변경(`POST /api/training/device-policies/{deviceId}`)은 장치 행을 잠근 트랜잭션에서 처리한다.
  - PINNED로 바꾸면 고정 모델이 아닌 적용 전(PENDING·DOWNLOADING·VALIDATING) 배포를 CANCELED로 바꾼다. APPLYING이면 409 `DEPLOYMENT_APPLYING`이며 정책도 바뀌지 않는다.
  - 고정 모델이 있으면: 같은 모델 배포가 진행 중이면 `IN_PROGRESS`, 장치 보고 활성 해시와 같으면 `ALREADY_ACTIVE`, 아니면 배포를 만들고 `REQUESTED`.
  - AUTO는 고정 모델을 비우고 진행 중 배포를 그대로 둔다.
  - 모든 변경은 `device_model_policy_history`에 남는다. 없는 장치 404, 없는 모델 409 `MODEL_NOT_FOUND`.
- `drift`: 고정 모델이 있고 장치가 보고한 activeSha256이 그 해시와 다르면 true. 자동으로 되돌리지 않으며 관리자가 고정 모델 재배포를 요청한다.

## 원본 녹화·구간 재생 (2026-09-30, V23)

영상 분석·검색 P1-a. 녹화 1건 = 장치·카메라·촬영 시작/종료 시각이 있는 MP4 파일 하나다. 재생 위치는 `요청 시각 - startedAt`(초)이며 범위는 `[startedAt, endedAt)`이다. 등록 경로는 워커 API이며, 2026-10-04부터 장치 송출의 MediaMTX 분할 녹화도 `source=STREAM`으로 등록한다(아래 송출 영상 검색 절).

| API | 인증 | 동작 |
|---|---|---|
| POST `/internal/ai/recordings` | 워커 Bearer(loopback 8201) | multipart `file`(MP4 `ftyp` 머리글, 최대 500 MiB), `deviceId`, `cameraId`, `startedAt`(ISO 8601), `durationSeconds`(0 초과 86400 이하), 선택 `source`(`FILE`·`STREAM`). 녹화 반환. 같은 장치·카메라·시작 시각에 같은 파일·길이를 다시 올리면 기존 녹화, 다르면 409 `RECORDING_CONFLICT` |
| GET `/api/recordings?deviceId=&cameraId=` | 관리자 세션 | 최근 시작 순 최대 100건 |
| GET `/api/recordings/{id}` | 관리자 세션 | 녹화 한 건 |
| GET `/api/recordings/locate?deviceId=&cameraId=&at=` | 관리자 세션 | `{recording, offsetSeconds, playbackPath}`. 해당 시각을 포함한 녹화가 없으면 404 `NO_RECORDING`. 겹치면 가장 늦게 시작한 녹화 |
| GET `/api/recordings/{id}/video` | 관리자 세션 | `video/mp4`, Range 요청 시 206, `Cache-Control: no-store, private` |

- 녹화 필드: `{id, deviceId, cameraId, startedAt, endedAt, durationSeconds, source:"FILE"|"STREAM", sha256, sizeBytes, createdAt}`. 시각은 마이크로초 단위로 저장한다.
- 오류 코드: `INVALID_CAMERA`, `INVALID_DURATION`, `INVALID_VIDEO_SIZE`, `UNSUPPORTED_VIDEO`(400), `DEVICE_NOT_FOUND`, `RECORDING_NOT_FOUND`, `RECORDING_FILE_MISSING`, `NO_RECORDING`(404).
- 파일은 `MEDIA_ROOT/recordings/{id}.mp4`에 둔다. 장치를 삭제하면 녹화 행도 삭제되지만 파일은 남으므로 정리 스크립트가 함께 지운다.
- 등록 CLI: `.venv/bin/python scripts/register-recording.py <mp4> --device <id> --camera <id> [--started-at <UTC ISO>]`. 길이는 OpenCV 프레임 수/fps로 계산한다.

## 탐지 배치·사람-보호구 연결 (2026-09-30, V24)

영상 분석·검색 P2. IoT가 한 카메라의 최대 60초 구간 YOLO·추적 결과를 배치로 보낸다. 송신자는 테스트 영상용 모의 IoT(`scripts/simulate-video-iot.py`)이며, 실제 IoT 송신은 2026-10-04 iot-server 세션에 계약을 인계해 구현 중이다(중앙 연동 미검증).

| API | 인증 | 동작 |
|---|---|---|
| POST `/api/iot/detections` | 장치 Bearer | 배치 저장·연결 요약. `{accepted:true, duplicate, batchId}` |
| GET `/api/detections/tracks?deviceId=&cameraId=&from=&to=` | 관리자 세션 | `[from,to)`와 겹치는 추적 요약(최대 1,000건, 기간 1일 이하). 첫 관찰 시각·배치·추적 ID 순 |

요청 본문:

```json
{"batchId":"uuid","deviceId":"...","cameraId":"...","sessionId":"uuid",
 "startedAt":"UTC ISO","endedAt":"UTC ISO","model":"ppe4-...","tracker":"bytetrack",
 "cuts":["UTC ISO"],
 "frames":[{"at":"UTC ISO","objects":[{"cls":"person","score":0.93,"box":[x1,y1,x2,y2],"trackId":"s3-t1"}]}]}
```

- 구간은 `[startedAt,endedAt)`, 60초 이하. 프레임 최대 600개·시각 오름차순·구간 안, 프레임당 객체 최대 100개. 박스는 0~1 정규화이며 x1<x2, y1<y2. `cls`는 소문자·밑줄(연결 규칙은 `person`·`hard_hat`·`safety_vest`만 사용).
- `trackId`는 `person`에만 쓸 수 있고 한 프레임에서 중복될 수 없다. 없으면 추적되지 않은 사람으로 센다. 같은 `sessionId` 안에서 추적 ID가 이어지며 배치 경계를 넘는 추적은 배치마다 요약 한 행씩 생긴다.
- `cuts`는 장면 전환 시각이다. 한 추적 ID가 컷 앞뒤에 모두 나오면 거부한다(IoT는 컷에서 추적기를 초기화하고 새 ID를 쓴다).
- 인증 장치와 `deviceId`가 다르면 403 `DEVICE_MISMATCH`, 등록 전 장치는 409 `DEVICE_NOT_REGISTERED`. 오류 코드(400): `INVALID_WINDOW`, `FUTURE_BATCH`, `FRAME_OUTSIDE_WINDOW`, `FRAMES_NOT_SORTED`, `INVALID_BOX`, `INVALID_TRACK`, `CUT_OUTSIDE_WINDOW`, `TRACK_SPANS_CUT`, 형식 오류 `INVALID_REQUEST`.
- 재전송: 같은 `batchId`·같은 내용은 추가 저장 없이 `duplicate:true`, 내용이 다르거나 다른 장치면 409 `BATCH_ID_CONFLICT`.
- 원본 프레임·컷은 `detection_batches.payload`에 보존한다. 규칙을 바꾸면 다시 계산할 수 있다.
- 시각은 오프셋이 있는 ISO 8601 문자열만 받는다(epoch 숫자 불가). 프레임 시각은 엄격히 증가해야 한다(같은 시각 두 개 불가). 0~1로 자른 뒤 폭·높이가 0인 박스는 보내지 않는다. `trackId`가 아직 없는 사람은 필드를 생략한다.
- 중복 판정은 해석한 본문 전체의 SHA-256이다. 재전송은 처음 저장한 JSON을 그대로 보내야 한다(점수 반올림 등이 달라지면 409).
- 배치 출처(V29 `detection_batches.source`): 이 API는 `IOT`, 중앙 색인 워커의 `/internal/ai/detections`는 `STREAM`.
- 구간 분석 등록(V29): `person`이 한 번도 없는 배치는 분석하지 않고 바로 `SKIPPED`(`skip_reason=no_person`)다. 사람이 있는 `IOT` 배치는 사람 프레임 수(최대 4)만큼 원본 프레임을 기다린다(아래 절).

연결 규칙 `ppe-assoc-v1`(중앙 `DetectionService`):

| 항목 | 규칙 |
|---|---|
| 안전모 후보 | 박스 중심이 사람 박스 가로 범위 안, 세로 `y1-0.10h ~ y1+0.35h`(머리 영역), 안전모 높이 0.5h 이하 |
| 조끼 후보 | 박스 중심이 사람 박스 가로 범위 안, 세로 `y1+0.15h ~ y1+0.85h` |
| 배정 | 보호구 박스 하나는 머리(`y1+0.12h`) 또는 몸통(`y1+0.45h`) 기준점에 가장 가까운 사람 한 명에게만 |
| 상태 | 추적의 관찰 프레임 중 2프레임 이상·20% 이상 연결 → `present`, 그 밖은 `unknown`. **YOLO 근거로 `absent`를 만들지 않는다** |
| 미연결 | 머리 영역 밖 안전모(손에 든 경우 등)·몸통 밖 조끼는 배치의 `unassigned_hard_hats`·`unassigned_vests`로만 센다 |

추적 요약 필드: `{batchId, sessionId, trackId, firstSeen, lastSeen, frames, maxScore, helmetFrames, vestFrames, helmet, vest, ruleVersion}`. `absent` 판정은 P3 Gemma 구간 분석이 시각 근거로만 만든다.

## 탐지 원본 프레임 (2026-10-04, V29)

장치 송출 영상에는 IoT가 그린 박스·클래스 라벨이 있어 Gemma가 그 글자를 판정 근거로 삼을 수 있다. 그래서 장치는 사람이 나온 배치마다 **오버레이를 그리기 전** 원본 프레임을 따로 보내고, 중앙은 이 이미지로 Gemma 구간 판정을 한다. 송출 녹화는 재생용으로 남는다.

| API | 인증 | 동작 |
|---|---|---|
| POST `/api/iot/detection-snapshots` | 장치 Bearer, multipart | 필드 `batchId`(UUID), `deviceId`, `at`(ISO 8601, 오프셋 포함), `file`(JPEG). `{accepted:true, duplicate}` |
| GET `/internal/ai/detections/iot-active?deviceId=&cameraId=` | 워커 Bearer | `{active}`: 최근 24시간 안에 이 카메라의 `IOT` 배치가 있으면 true. 색인 워커가 재탐지 여부를 정한다 |

- 대상은 `person`이 있는 배치이며, 사람이 나온 프레임 중 시간상 고르게 최대 4장을 보낸다. 배치를 먼저 보내 성공한 뒤 보낸다.
- 사람 감지 전송(2026-10-07 합의, IoT 미구현): 침입 순간 전송과 별도로, 침입 구역이 없는 카메라(웹캠 포함)도 `person`이 검출되면 프레임 1개 배치와 원본 1장을 보낸다. 사람이 처음 나타난 프레임, `hard_hat`·`safety_vest`가 새로 검출된 프레임(오탐 후보)은 바로, 사람이 계속 보이면 카메라별 최소 간격(기본 10초)마다 1장이다. 송출 영상은 오버레이 그대로 두고 클립 재생에 쓴다. 중앙 계약 변경은 없다.
- `at`은 배치 `frames[].at` 중 하나와 같은 시각이어야 한다(표기 오프셋은 달라도 됨). 이미지는 긴 변 768px 이하·품질 80 정도의 JPEG, 1MiB 이하, 각 변 32px 이상을 권장·요구한다. 원본 바이트를 그대로 저장하고 SHA-256으로 재전송을 판정한다.
- 저장 위치: `MEDIA_ROOT/detection-snapshots/{batchId}/{at 마이크로초}.jpg`. 배치가 지워지면(장치 삭제 등) 행은 함께 지워지고 파일은 1시간 주기 정리에서 지운다.

| 상황 | 상태·본문 | 장치 처리 |
|---|---|---|
| 저장 / 같은 이미지 재전송 | 200 `{"accepted":true,"duplicate":false}` / `duplicate:true` | 완료 |
| 배치가 아직 없음(또는 다른 장치의 배치) | 409 `BATCH_NOT_FOUND` | 백오프 후 재시도 |
| 같은 배치·시각에 다른 이미지 | 409 `SNAPSHOT_CONFLICT` | 재시도하지 않음 |
| `at`이 배치 프레임에 없음 | 400 `SNAPSHOT_NOT_IN_BATCH` | 재시도하지 않음 |
| 배치당 4장 초과 | 400 `TOO_MANY_SNAPSHOTS` | 재시도하지 않음 |
| JPEG 아님·깨짐·32px 미만 | 400 `INVALID_IMAGE` | 재시도하지 않음 |
| 필드 누락·UUID/시각 형식 오류 | 400 `INVALID_REQUEST` | 재시도하지 않음 |
| 1MiB 초과 | 413 `FILE_TOO_LARGE` | 재시도하지 않음 |
| 토큰 없음·잘못됨 / `deviceId` 불일치 | 401 `UNAUTHORIZED` / 403 `DEVICE_MISMATCH` | 재시도하지 않음 |
| 네트워크 오류·5xx·429 | – | 같은 내용으로 백오프 재시도 |

구간 분석 대기 규칙(`observations.snapshot_expected`·`snapshot_due`·`frame_source`):

| 조건 | 결과 |
|---|---|
| 기다리던 원본 프레임(사람 프레임 수, 최대 4)이 모두 옴 | 녹화가 없어도 바로 분석. `frame_source=SNAPSHOT` |
| 기한(`max(구간 끝, 수신 시각) + 120초`)이 지났고 원본 프레임이 일부라도 있음 | 있는 원본 프레임으로 분석. `SNAPSHOT` |
| 기한이 지났고 원본 프레임이 없음 | 구간 시작을 포함한 녹화가 있으면 녹화(송출이면 오버레이 포함)에서 4장을 뽑아 분석. `RECORDING`, 프롬프트 `segment-v4-overlay`(장치가 그린 박스·글자를 근거로 쓰지 말라는 안내 추가). 녹화도 없으면 계속 기다림 |
| `STREAM`(중앙 색인) 배치·파일 등록 데모 | 원본 프레임을 기다리지 않고 녹화로 분석. `RECORDING` |

- 검색 결과(`GET /api/observations/search`, 질문 결과)에 `frameSource`(`SNAPSHOT`·`RECORDING`·V29 이전 null)를 추가했다. `/video-search` 결과 카드는 `RECORDING`이면 "녹화 화면 판정"을 표시한다.
- 녹화가 없는 구간(원본 프레임만으로 분석)은 `recordingId`·`playbackPath`가 null이며 재생할 수 없다.
- 원본 프레임이 분석 뒤에 도착해도 다시 분석하지 않는다.

## 구간 분석·조건 검색·질문 대화 (2026-09-30, V25)

영상 분석·검색 얇은 한 바퀴(P3·P4·P5 최소). Gemma는 ① 10초 구간의 사람별 안전모·조끼 판정과 요약, ② 자연어 질문 → 검색 조건만 만든다. 검색은 중앙 PostgreSQL이 한다. 워커는 `ai-worker/observer.py`(dev.py가 `observer`로 실행)이며 기존 `worker.py`와 분리되어 학습 작업에 막히지 않는다.

| API | 인증 | 동작 |
|---|---|---|
| POST `/internal/ai/observations/claim` | 워커 Bearer | 구간 작업 임대(120초). 없으면 204. `{batchId, leaseToken, deviceId, cameraId, startedAt, endedAt, recordingId, recordingPath, offsetSeconds, durationSeconds, detections:{frames,cuts}, tracks:[{trackId,frames,helmet,vest}]}` |
| POST `/internal/ai/observations/{batchId}/heartbeat`·`/complete`·`/fail` | 워커 Bearer | 임대 연장·결과 저장·실패. 임대가 없거나 다르면 409 `LEASE_LOST` |
| POST `/internal/ai/search/questions/claim` | 워커 Bearer | 질문 임대(90초). `{id, leaseToken, message, now, history:[{message,filter}], cameras:[{deviceId,cameraId,firstAt,lastAt,segments}]}` |
| POST `/internal/ai/search/questions/{id}/answer`·`/fail` | 워커 Bearer | `{leaseToken, filter, reply, elapsedMs}` 또는 `{leaseToken, error}` |
| GET `/api/observations/search?deviceId=&cameraId=&from=&to=&helmet=&vest=&text=` | 관리자 세션 | 분석 완료 구간 검색(최신순 최대 50개, 시작 시각 내림차순) |
| POST `/api/search/questions` | 관리자 세션+CSRF | `{conversationId?, message(≤500)}`. 대화가 없으면 새로 만든다. 같은 대화에 답을 기다리는 질문이 있으면 409 `QUESTION_PENDING`, 없는 대화 404 |
| GET `/api/search/questions/{id}` | 관리자 세션 | 질문 상태. COMPLETED면 `filter`·`reply`와 그 조건의 `results`(조회할 때마다 다시 검색) |
| GET `/api/search/conversations/{id}` | 관리자 세션 | 대화의 질문 목록(결과 제외) |

- 작업 생성: 탐지 배치를 저장할 때 같은 트랜잭션에서 구간 작업(`observations`, batchId 동일)을 만든다. 구간 시작 시각을 포함한 원본 녹화가 있어야 워커가 가져가며, 없으면 QUEUED로 기다린다.
- 구간 분석: 녹화에서 구간 안 균등 간격 4장을 읽고, 0.3초 이내 탐지 프레임의 추적 사람 박스와 ID 라벨을 그려 Gemma에 준다. 표본에 박스가 보인 추적만 사람 참조(JSON 스키마 enum)로 쓴다. 4장 모두 평균 밝기 12 미만이면 SKIPPED(`dark`).
- 완료 검증: 사람 참조는 그 배치의 추적 ID만, 중복 불가(400 `UNKNOWN_TRACK`), 상태는 present/absent/unknown(400 `INVALID_STATE`), 완료는 요약 필수. 다시 분석하면 사람 판정은 최신 한 벌만 남는다. 임대 만료는 3회까지 재시도 후 FAILED.
- 사람 판정 필드: `{trackId, helmet, vest, evidence, yoloHelmet, yoloVest}`. `yolo*`는 P2 연결 규칙 결과이며 검색 조건에는 Gemma 판정을 쓴다.
- 검색 조건 `filter`: `{deviceId, cameraId, from, to, helmet, vest, text}`. null은 조건 없음. from·to가 없으면 그쪽 제한이 없고 둘 다 없으면 전체 기간이다. 둘 다 있으면 to가 from보다 뒤여야 한다(400 `INVALID_RANGE`). helmet·vest는 같은 사람이 두 조건을 모두 만족해야 한다. `text`는 요약·근거의 부분 일치(LIKE 특수문자는 글자 그대로).
- 결과 구간: `{batchId, deviceId, cameraId, startedAt, endedAt, summary, persons, matched, recordingId, offsetSeconds, playbackPath}`. `matched`는 보호구 조건에 맞은 추적 ID, `offsetSeconds`는 녹화 안 재생 위치.
- 질문 해석: Gemma는 날짜(YYYY-MM-DD)·24시간 시각·"쯤" 여부·보호구·문구만 고르고, 한국 시간 기간 계산은 워커 코드가 한다("쯤"은 ±30분, 시각 하나는 1시간, 날짜만이면 하루). 사람·작업자·장면 같은 일반 단어는 문구 조건에서 뺀다. 질문과 앞 대화에 날짜·시간 표현이 없으면 기간 조건을 만들지 않는다(전체 기간). 이어지는 질문은 같은 대화의 최근 5개 조건을 함께 준다. 질문 임대가 만료되면 다시 시도하지 않고 FAILED로 알린다.

### 장면 집계 판정 (2026-10-05, V30, `segment-v4`)

사람이 많은 구간(20~35명)에서 사람마다 판정·근거를 쓰면 응답이 길어져 구간당 21~42초가 걸리고 길이 초과가 났다. 그래서 Gemma는 구간 전체를 보고 인원만 집계한다. 호출은 이전처럼 구간당 1번(이미지 4장)이다.

| 집계(`observations` 열, 결과 `counts`) | 의미 |
|---|---|
| `people` | 구간에 보이는 사람 수 |
| `vestPresent` | 작업자 수. 작업자 = 조끼(형광·짙은 색 작업조끼 포함)를 입은 사람 |
| `vestAbsent`·`vestUnknown` | 상체가 보이는데 조끼가 없는 사람(행인·승객 포함)·조끼 여부 불명 |
| `helmetPresent`·`helmetAbsent`·`helmetUnknown` | **작업자만** 센 안전모 착용·미착용·판단 불가. 작업자가 아닌 사람의 안전모는 세지 않는다 |
| `workersNoHelmet` | 작업자 중 안전모 미착용(= `helmetAbsent`). V30 열 주석의 "사람 전체 기준"은 `segment-v3` 기준이며 v4부터 안전모 집계는 작업자 기준이다 |

- 완료 본문에 `counts`(위 8개 정수, 0~500)를 더했다. 완료(`COMPLETED`)에서만 허용하고, 안전모 합·조끼 합이 `people`보다 크거나 `workersNoHelmet`이 `min(vestPresent, helmetAbsent)`보다 크면 400 `INVALID_COUNTS`다. 워커는 저장 전에 작업자 수 ≥ 안전모 합, 사람 수 ≥ 조끼 합이 되게 고친다.
- `persons`(사람별 판정)는 이제 **안전모 미착용 작업자 의심자**만 최대 3명이며, 집계의 `helmetAbsent`를 넘지 않는다. 근거 문장과 YOLO 연결 결과가 함께 저장된다.
- 검색: 집계가 있는 구간은 `helmet=present|absent|unknown` → 해당 안전모 집계 > 0, `vest=…` → 해당 조끼 집계 > 0, `helmet=absent`와 `vest=present`를 함께 주면 `workersNoHelmet` > 0. 집계가 없는 V30 이전 구간은 기존처럼 같은 사람이 두 조건을 모두 만족하는지로 찾는다.
- 결과 구간에 `counts`(이전 구간은 null)를 더했다. `/video-search` 카드에 "사람 N · 조끼 착용 N · 안전모 미착용 N" 한 줄을 표시한다. 집계로 찾은 구간은 `matched`(강조할 사람)가 비어 있을 수 있다.

### 자세(쓰러짐) 판정과 침입 순간 전송 (2026-10-05, V31, `segment-v5`·`question-v4`)

- Gemma는 보호구보다 먼저 사람의 자세를 본다. 집계에 `fallen`(쓰러져 있거나 누워 있거나 넘어지는 사람 수, 작업자 여부 무관)을 더했다(`observations.fallen`, 결과 `counts.fallen`, 완료 본문 `counts.fallen` 선택·`people` 이하). 앉거나 허리를 굽힌 작업 자세는 쓰러짐이 아니다.
- 의심자(`persons`)는 쓰러진 사람(근거 앞에 `[쓰러짐]`)을 먼저, 안전모 미착용 작업자와 합쳐 최대 3명이며 각각 집계 수를 넘지 않는다.
- 검색 조건 `fallen=true`(`GET /api/observations/search?fallen=true`, 질문 조건 `filter.fallen`)는 `fallen > 0` 구간을 찾는다. 질문 해석은 "쓰러진/넘어진/누워 있는/사고 난 사람"을 `fallen=true`로 바꾸고, 그 표현은 문구 조건으로 쓰지 않는다.
- `/video-search` 카드는 쓰러진 사람이 있으면 집계 줄을 빨간색으로 "⚠ 쓰러짐 N"을 표시한다.

침입 순간 전송(IoT 2026-10-05 합의, 중앙 API 변경 없음):

| 순서 | IoT | 중앙 |
|---|---|---|
| 1 | 침입을 감지한 순간의 프레임 하나로 배치 전송: `startedAt=at`, `endedAt=at+1ms`, `frames=[{at, objects}]`, `batchId=UUIDv5(침입 이벤트 UUID)` | 사람이 있으면 원본 1장을 기다리는 구간 작업 등록 |
| 2 | 같은 `batchId`·`at`으로 오버레이 없는 원본 1장 전송 | 도착 즉시 원본으로 Gemma 장면 집계(쓰러짐·작업자·안전모) |
| 3 | 송출은 계속(재생용). 상시 탐지 배치 전송은 끈다 | 최근 24시간 IoT 배치가 있는 카메라는 송출 재탐지를 하지 않으므로, 침입 순간 밖의 시간대는 분석하지 않는다 |

- 침입 이벤트(`/api/iot/events`)와 구간 판정은 장치·카메라·시각으로 맞춰 본다(연결 필드 없음).

### 원본 이미지 판정·검색용 발견 사항 (2026-10-05, V32, `segment-v6`)

- Gemma에는 박스·라벨을 그리지 않은 원본 프레임만 준다. 그린 라벨이 작은 이미지에서 머리를 가려 안전모 미착용 오판이 났기 때문이다. 박스를 그린 이미지는 결과 화면 대표 이미지에만 쓴다.
- 응답: 장면 집계(위와 같음)·요약(2~3문장)·`findings`(눈에 띄는 사실 최대 6개, 자세·위치·옷차림·보호구·작업·장비·위험 상황). 발견 사항은 줄바꿈으로 이어 `observations.details`(완료 본문 `details`, 2000자 이하)에 저장한다.
- 사람별 판정(`persons`·`observation_persons`)은 v6부터 만들지 않는다(사람 참조 라벨이 없다). 결과의 `persons`·`matched`는 빈 배열이다.
- 검색 문구 조건(`text`, 질문의 사물·행동 명사)은 요약과 발견 사항을 부분 일치로 찾는다. 결과에 `details`를 더했고 `/video-search` 카드에 목록으로 보인다.

### 화재·연기 판정 (2026-11-10, V45, `segment-v7`·`question-v6`)

- Gemma 장면 판정에 `fire`(불꽃·화염·폭발 섬광이 보임)·`smoke`(연기가 보임) boolean을 더했다(`observations.fire`·`smoke`, 완료 본문 `counts.fire`·`counts.smoke` 선택, 결과 `counts.fire`·`counts.smoke`). V45 이전 구간은 null이라 이 조건으로 찾히지 않는다.
- 사람이 없는 탐지 배치도 YOLO가 `fire`·`smoke`를 검출한 프레임이 있으면 `no_person`으로 건너뛰지 않고 분석한다. 장치 배치는 사람 또는 불·연기 프레임 수(최대 4)만큼 원본 프레임을 기다린다. 현재 IoT는 화재·연기 모델을 돌리지 않는다(데모 `scripts/fire-search-demo.py`만 Roboflow 공개 모델 검출을 보낸다). 대표 이미지에는 불·연기 박스를 그리지만 Gemma에는 원본만 준다.
- 검색 결과에 `yoloFire`·`yoloSmoke`(그 배치에 YOLO fire·smoke 검출이 있었는지)를 더했다. `/video-search` 카드는 Gemma 판정과 겹치면 "✓ YOLO·Gemma 둘 다 확인"을 표시한다.
- 검색 조건 `fire=true`·`smoke=true`(`GET /api/observations/search`, 질문 조건 `filter.fire`·`filter.smoke`): 하나만 있으면 그 값이 true인 구간, 둘 다 있으면 어느 하나라도 true인 구간. 질문 해석은 "화재·불"을 둘 다, "연기만"을 `smoke`만으로 바꾸고 그 표현은 문구 조건으로 쓰지 않는다.
- 질문 해석은 숫자 시각 없는 시간대(새벽 00:00~06:00, 아침 06:00~09:00, 오전 00:00~12:00, 점심 11:00~14:00, 오후 12:00~18:00, 저녁 18:00~21:00, 밤 21:00~23:59)를 범위로 바꾼다. 이전에는 "새벽"을 06:00~07:00으로 해석했다.

### 녹화 클립 재생 (2026-10-05)

| API | 인증 | 동작 |
|---|---|---|
| GET `/api/clips?deviceId=&cameraId=&at=&before=10&after=20` | 관리자 세션 | 장치 송출 녹화의 `[at−before, at+after]` 클립(fMP4, `video/mp4`, Range 지원). 합 120초 이하. 잘못된 값 400 `INVALID_CLIP`, 녹화 없음 404 `CLIP_NOT_FOUND`, 재생 서버 연결 실패 503 |

- MediaMTX 내장 재생 서버(`playback`, 127.0.0.1:9996, 인증은 중앙이 하므로 MediaMTX 인증에서 제외)가 1분 분할 파일을 이어 붙인다. 쓰는 중인 분할도 읽으므로 침입 약 20~25초 뒤부터 재생된다(뒤 20초가 아직 없으면 그만큼 짧은 클립).
- 송출 지연 보정: 녹화 시각은 중앙 수신 기준이라 장치 시각보다 늦다. `STREAM_LATENCY_MS`(기본 1600)만큼 클립 시작을 늦춘다. 색인 워커의 녹화 등록도 `STREAM_LATENCY_SECONDS`(기본 1.6)를 뺀다. 2026-10-05 침입 3건에서 원본 이미지와 클립 프레임을 대조해 1.2~2.0초(중앙값 1.6초)로 측정했다.
- MediaMTX 녹화 보존은 30일(`recordDeleteAfter: 720h`, 2026-11-11 7일에서 변경)이다. 색인 워커가 만드는 중앙 녹화 사본(`MEDIA_ROOT/recordings`)은 여전히 보존 기한이 없다.
- 요청 시작이 녹화 범위 앞이면(송출 시작 직후 장면) MediaMTX가 404를 주므로, 장면이 든 녹화 범위의 시작으로 당겨 그만큼 짧은 클립을 준다. 장면 시각 자체가 녹화 범위 밖이면 404.
- 검색 결과의 `clipPath`는 MediaMTX 녹화 목록(`/list`)에 그 시각이 있을 때만 준다(검색 한 번에 장치·카메라당 한 번 조회). 없으면 null이고 화면 카드에 "녹화 없음"을 표시한다. 재생 실패 시 플레이어 아래에 이유를 표시한다(2026-10-05 사용자 "클립 재생 안 됨" 신고: 송출이 꺼져 있던 시각과 녹화 시작 직후 구간에도 재생 버튼이 나와 실패했다).
- 검색 결과에 `clipPath`를 더했다. 파일로 등록한 데모 녹화(`FILE`)가 아닌 구간은 `clipPath`(구간 시작 10초 전부터 30초)로 재생하고, 데모는 기존 `playbackPath`+`offsetSeconds`를 쓴다.
- 2026-10-05 수정(사용자 신고 "영상이 딱 1초", "구간이 아니라 전체를 보여줌"): MediaMTX `format=fmp4`는 전체 길이가 0으로 기록되어(`mvhd` duration 0, `mehd` 없음) 브라우저가 첫 조각(약 1초)만 길이로 봤다. `format=mp4`(일반 MP4, 길이 기록)로 바꿨다. `clipPath`는 `before=3&after=(구간 길이+5)`를 붙여 해당 구간만 자른다(침입 순간 배치는 약 8초). 데모 `playbackPath` 재생은 화면이 구간 위치 2초 전부터 구간 끝 3초 뒤에서 한 번 멈춘다. 한 열 배치(폭 1280px 이하)에서 결과를 누르면 맨 위 재생 화면으로 스크롤한다.

### 에이전트형 화면 보강 (2026-09-30, V26)

| API | 인증 | 동작 |
|---|---|---|
| GET `/api/observations/{batchId}/thumbnail` | 관리자 세션 | 구간 대표 이미지(JPEG, 추적 박스·ID 표시). 없으면 404 `THUMBNAIL_NOT_FOUND` |
| POST `/api/search/questions/{id}/cancel` | 관리자 세션+CSRF | 답을 기다리는 질문을 CANCELED로. 끝난 질문 409 `QUESTION_FINISHED`, 없는 질문 404 |

- 구간 완료 `complete`에 선택 필드 `thumbnail`(base64 JPEG, 300KiB 이하, JPEG 머리글 검사 → 400 `INVALID_THUMBNAIL`). `MEDIA_ROOT/observations/{batchId}.jpg`에 저장하고 결과 구간에 `thumbnailPath`를 준다. 장치를 삭제해도 파일은 남으므로 정리 스크립트가 함께 지운다.
- 질문 답 `answer`에 선택 필드 `trace`(16KiB 초과 시 `{truncated:true}`): `{model, promptVersion, context, message, output(Gemma 원본 JSON), range, promptTokens, outputTokens, elapsedMs}`. 질문 조회 응답의 `trace`로 그대로 돌려주며 화면 "중간 단계"에 표시한다. 시스템 프롬프트 전문은 넣지 않는다.
- 질문 해석 `question-v2` 보강: 시각은 `HH:MM[:SS]`, 같은 시작·끝이면 그 1분. 장치·카메라 조건은 질문(또는 같은 대화의 앞 질문) 문장에 그 이름이 있을 때만 쓴다. 이어지는 질문에 넘기는 이전 조건은 하루 전체면 날짜만 보여 준다.

### 장애 복구·응답 검증·지난 대화 (2026-10-02, 마이그레이션 없음)

| API | 인증 | 동작 |
|---|---|---|
| POST `/internal/ai/observations/{batchId}/release` | 워커 Bearer | `{leaseToken, error}`. 분석 모델(Ollama) 연결 실패처럼 작업 자체의 문제가 아니면 시도 횟수를 되돌리고(1 감소, 최소 0) QUEUED로. 임대가 없거나 다르면 409 `LEASE_LOST` |
| POST `/api/observations/retry-failed?deviceId=` | 관리자 세션+CSRF | FAILED 구간을 QUEUED·시도 0회로 되돌린다(장치 생략 시 전체). `{requeued}`. 잘못된 장치 ID 400 `INVALID_DEVICE`. 이전 사람 판정은 다음 완료 때 교체된다 |
| GET `/api/search/conversations` | 관리자 세션 | 본인 대화 최근 50개(질문이 있는 대화만, 마지막 질문 시각 내림차순). `[{id, title(첫 질문), questions, createdAt, updatedAt}]` |
| DELETE `/api/search/conversations/{id}` | 관리자 세션+CSRF | 본인 대화와 질문 삭제 204. 없거나 다른 관리자 대화 404. 답을 기다리는 질문이 있어도 삭제되며 워커의 늦은 답은 저장되지 않는다 |

- 구간 작업 임대 응답에 `attempt`(이번 시도 번호, 1부터)를 추가했다.
- 서버 주기 정리(10초, `app.observations.sweep-ms`): 만료된 구간 임대는 3회까지 QUEUED, 이후 FAILED. 만료된 질문 임대는 FAILED. 워커가 60초 안에 가져가지 않은 QUEUED 질문은 FAILED("영상 분석 워커가 응답하지 않습니다"). 이전에는 워커가 다음 작업을 가져갈 때만 정리해 워커가 멈추면 작업이 그대로 남았다.
- 워커(`observer.py`): Ollama `/api/version`이 응답하지 않으면 작업을 가져가지 않는다. 분석 도중 연결 거부·끊김은 `release`, HTTP 오류·응답 시간 초과는 일반 실패(시도 횟수 사용)로 둔다. 고장 난 모델이 시도 횟수 소모 없이 같은 작업을 끝없이 되돌리지 않게 하기 위해서다. 질문 도중 연결 실패는 "분석 모델이 응답하지 않습니다"로 FAILED.
- 구간 분석 `segment-v2`: 응답을 저장 전에 검사해 길이 초과(`done_reason=length`)·JSON 아님·필수 필드 누락·모르는 사람 참조·허용되지 않은 판정값이면 `모델 응답 형식 오류: …`로 실패시킨다. 재시도(`attempt`>1)는 온도 0.4·seed=attempt로 바꿔 같은 오답 반복을 피한다.
- 이름 가림: Gemma가 프레임의 글자를 `screenText`로 따로 옮기게 하고(저장·로그 안 함), 성씨로 시작하는 세 글자 낱말을 이름 후보로 삼아 요약·근거에서 `○○○`로 바꾼다. 화면 글자와 무관하게 직함 앞 이름(`김철수 씨`), `/` 나열(`권도현/이영섭`), 괄호 안 나열(`(이영섭, 박민수)`)도 가린다. 규칙 기반이라 성씨로 시작하지 않는 이름·외국 이름·두 글자 이름은 놓칠 수 있다.

## 오탐 확인·관리자 검토 (2026-10-07, V33·V34)

장치가 보낸 원본 프레임(탐지 원본 프레임 절)에 YOLO `hard_hat`·`safety_vest`가 있으면 오탐 확인 대상(`fp_checks`)이 된다. observer 워커가 박스마다 Gemma로 판정(real·false·unsure)하고, 오탐·애매가 있으면 관리자 확인 대기(`PENDING`), 모두 정탐이면 `NOT_NEEDED`다. **Gemma 판정만으로는 데이터셋에 넣지 않는다**(2026-10-07 검증에서 공항 남색 조끼·실제 안전모를 오탐으로 판정). 관리자가 박스별로 정탐·오탐을 정해 승인하면 중앙이 원본과 오탐 박스만 뺀 YOLO 라벨을 누적 데이터셋에 쓴다.

| API | 인증 | 동작 |
|---|---|---|
| POST `/internal/ai/fp-checks/claim?deviceId=` | 워커 Bearer | 작업 임대(120초). `{id, leaseToken, attempt, batchId, at, deviceId, cameraId, path, width, height, objects:[{index, cls, score, box}]}`. `deviceId`는 검증용 범위 제한 |
| POST `/internal/ai/fp-checks/{id}/complete` | 워커 Bearer | `{leaseToken, verdicts:[{index, verdict, seen, reason}], model, promptVersion, elapsedMs}`. 보호구 박스마다 정확히 하나(아니면 400 `INVALID_VERDICTS`), 임대 상실 409 `LEASE_LOST` |
| POST `/internal/ai/fp-checks/{id}/fail`·`/release` | 워커 Bearer | 실패(3회까지 재시도)·모델 연결 장애 되돌림(시도 횟수 미소모) |
| GET `/api/training/fp-checks?review=&limit=` | 관리자 | `{summary, dataset:{url, train, val, boxes}, items:[{item, imagePath}]}`. `review`는 `PENDING`·`APPROVED`·`REJECTED`·`NOT_NEEDED`·`AUTO`(자동 파이프라인 판별, V39·V40). `summary.auto`는 자동 판별 수 |
| GET `/api/training/fp-checks/{id}` | 관리자 | `{item, imagePath, width, height, objects}` (프레임의 YOLO 객체 전체) |
| GET `/api/training/fp-checks/{id}/image` | 관리자 | 원본 JPEG |
| POST `/api/training/fp-checks/{id}/review` | 관리자+CSRF | `{action: APPROVE\|REJECT, removed:[오탐 보호구 박스 index]}` → `{item, dataset}`. `PENDING`이 아니면 409 `REVIEW_NOT_PENDING`, 사람·없는 박스 지정은 400 `INVALID_REMOVED` |

- 승인 데이터셋: `REVIEW_DATASET_ROOT`(dev.py는 `.artifacts/ai-assets/datasets/admin-fp`, 기본 `MEDIA_ROOT/admin-fp`)에 `admin_fp_{batchId}_{at 마이크로초}.jpg`와 라벨을 쓴다. 첫 승인은 val, 이후 이름 해시로 약 10%가 val이다. train·val이 모두 생기면 외부 데이터셋 `local:admin-fp`(화면 이름 "관리자 승인 오탐 보강")로 등록되고 이후 승인마다 수가 갱신된다. 승인 기록이 사라진 파일은 1시간마다 지운다.
- 제외 카메라: `REVIEW_EXCLUDE_CAMERAS`(기본 `test-video*`). 테스트 영상은 기준·외부 데이터셋 이미지로 만들어 학습에 넣으면 평가가 오염되므로 확인 대상에 넣지 않는다.
- Gemma 판정(`fp-v4`): 장면(빨간 박스)·확대 이미지와 사람이 확인한 현장 예시(`scripts/build-fp-references.py` → `.artifacts/ai-assets/fp-references/`)를 함께 본다. 오탐 판정은 YOLO 판단을 알려 주지 않은 두 번째 질문(조끼는 반사띠·형광색·덧입은 조끼 여부)이 모두 '아니오'일 때만 확정하고, 엇갈리면 애매다.

### 오탐 판단 기억(RAG, 2026-10-09, V37)

사람이 정탐·오탐을 판단한 보호구 박스를 CLIP 이미지 임베딩(open_clip `ViT-B-16`·`laion2b_s34b_b88k`, 512차원, 정규화)으로 `fp_memory`에 저장하고(pgvector `vector(512)`, HNSW 코사인 색인), 오탐 확인 때 같은 클래스의 비슷한 사례를 찾는다. 임베딩·확대 사진은 호스트 워커(`ai-worker/fp_memory.py`)가 만들고 중앙은 저장·검색만 한다. 확대 영역은 Gemma가 보는 확대 사진과 같다(`fp_check.crop_region`).

| API | 인증 | 동작 |
|---|---|---|
| GET `/internal/ai/fp-memory/pending` | 워커 Bearer | 임베딩이 빈 관리자 판단(최대 20) `[{id, cls, box, imagePath}]` |
| POST `/internal/ai/fp-memory/{id}/embedding` | 워커 Bearer | `{vector:[512], model, crop: JPEG base64(최대 2MB)}`. 차원·값·사진 오류 400(`INVALID_VECTOR`·`INVALID_CROP`), 없는 id 404 |
| POST `/internal/ai/fp-memory/seed` | 워커 Bearer | Claude 기본 사례 `{origin, cls: hard_hat\|safety_vest, label: real\|false, box, note, vector, model, crop}` → `{id}`. 같은 `origin`은 갱신 |
| POST `/internal/ai/fp-memory/search` | 워커 Bearer | `{cls, vector, k(1~20, 기본 8)}` → 정탐·오탐 판단마다 가장 비슷한 k개를 합친 `[{id, source, label, similarity, note, createdBy, cropPath}]`(유사도 높은 순) |
| GET `/api/training/fp-memory/{id}/image` | 관리자 | 사례 확대 사진 JPEG(판정 근거 표시) |

- 출처: `CLAUDE`(`scripts/seed-fp-memory.py`, 10/07·10/08 웹캠을 Claude가 판별한 88건: 안전모 오탐 대머리 13, 조끼 오탐 베이지 셔츠 52, 조끼 정탐 남색 작업 조끼 23), `ADMIN`(관리자 승인 시 보호구 박스마다 생성. 오탐으로 뺀 박스 `false`, 남긴 박스 `real`. 반려는 기억하지 않는다). 관리자 기억은 원본 오탐 확인 행이 지워지면 함께 지워지고, 확대 사진(`MEDIA_ROOT/fp-memory/{id}.jpg`)은 1시간마다 정리한다.
- observer는 매 반복 처음에 빈 임베딩을 채운다(박스당 0.1초 안팎). 승인한 판단은 바로 다음 오탐 확인부터 쓰인다.
- 판정 `fp-v5`: ① 박스 확대 사진을 임베딩해 정탐·오탐 사례를 찾고, 두 판단의 최고 유사도 차이가 0.03 이상이면 더 비슷한 쪽 판단을 따른다(`method: memory`, Gemma 호출 없음). 한쪽 사례만 있으면 유사도 0.9 이상일 때만 따른다. ② 아니면 비슷한 사례(판단별 최대 2개)를 고정 예시 대신 붙여 Gemma가 판정한다(`method: rag`, 오탐 재확인 규칙은 `fp-v4`와 같다). ③ 기억 검색이 실패하거나 사례가 없으면 고정 예시로 판정한다(`method: gemma`).
- 완료 `verdicts[]`에 선택 필드 `method`(`gemma`\|`memory`\|`rag`)와 `match:{id, source, label, similarity, opposite}`(근거 사례·반대 판단 최고 유사도)를 그대로 저장한다. `GET /api/training/fp-checks`는 `memory:{claude, admin, pending, real, falses}` 수를 함께 준다.
- 기억 판정은 데이터셋에 넣지 않는다. 오탐이면 여전히 관리자 확인(`PENDING`)이며, 데이터셋은 관리자 승인으로만 쌓인다. 근거와 성과는 `docs/FP_MEMORY_RAG.md`.

### 영상 검색 대화 연결

질문 조건(`filter`)에 `review: "pending"`이 있으면(Gemma `question-v5`가 "관리자 확인이 필요한 사진", "오탐 의심" 같은 질문으로 판단) 질문 결과는 구간 대신 `reviews`(위 `items`와 같은 형식, 장치·카메라·기간 조건 적용, 최대 100장)다. 데이터셋 만들기·학습·배포처럼 검색이 아닌 작업 요청에는 "대화에서 직접 할 수 없다"는 안내를 답한다. `/video-search`의 첫 예시 질문 "관리자 확인이 필요한 사진 있어?"를 누르면 바로 전송된다.

### 파이프라인 외부 데이터셋 선택

- `local:` 데이터셋(직접 확인·관리자 승인 보강)은 개수 제한이 없고, 로보플로우 데이터셋은 5개까지다(초과 400 `TOO_MANY_EXTERNAL`). 요청 목록 최대 30개.
- GET `/api/training/external-datasets/lineage?baseModel=release:{id}` → `{inBase:[외부 데이터셋 id]}`: 베이스 모델 학습 계보에서 이미 쓴 데이터셋(이어받기로 포함됨). 화면은 "베이스 모델에 포함"으로 표시하고 선택 해제를 안내한다.

## 자동 파이프라인: 오탐 의심 사진 자동 판별 (2026-10-21, V39·V40)

이전 자동 파이프라인(V17)은 수집 이미지를 베이스 모델 초안 라벨로 학습해 모델의 오탐(셔츠를 조끼로 본 박스 등)이 정답으로 들어갔다. 사용자 결정으로 그 경로를 쓰지 않고, 10/21 이전의 학습에 쓰지 않은 수집 이미지 8,481장을 삭제했다. 지금은 매일 정해진 시각에 오탐 의심 사진을 박스별로 자동 판별해 날짜별 보강 데이터셋·오탐 판단 기억을 쌓고, 판별 사진이 기준 수 이상이면 로컬 보강 데이터셋 전체로 학습한다. 배포는 하지 않는다. 판별자는 Gemma가 기본이고(V40, 사용자 요청), 설정으로 Claude 헤드리스를 고를 수 있다.

| 단계 | 담당 | 내용 |
|---|---|---|
| 실행 판단 | 중앙 | 켜져 있고 실행 시각(기본 18:00 KST)이 지났는데 오늘 예약 실행을 안 했거나, 관리자 '지금 실행' 요청이 있으면 실행 기록(`auto_fp_runs`, RUNNING, 판별자 포함)을 만든다. 한 번에 하나만 돈다 |
| 판별 대상 | 중앙 | 시작점(`since`)부터 지금까지 촬영된 오탐 의심 사진(`fp_checks`) 중 관리자가 처리하지 않은 것(`PENDING`·`NOT_NEEDED`·Gemma 확인 전). 검증·시연 장치와 `test-video*` 카메라는 뺀다. 최대 600장, 넘으면 나머지는 다음 실행. 오탐 확인이 이미 낸 Gemma 판정(`gemmaVerdicts`)을 함께 준다 |
| 초안 | 호스트 작업 `ai-worker/auto_fp.py`(dev.py `autofp`) | 그때 장치에 적용된 모델로 원본을 다시 추론한다. 판별 대상은 조끼 0.2·안전모 0.3 이상 검출과 장치가 보낸 보호구 박스(겹치지 않는 것), 초안은 사람 0.25·콘·장치 0.4 이상 |
| 판별(GEMMA, 기본) | 호스트 작업 + Ollama `gemma4:12b` | 오탐 확인과 같은 `fp-v5`(`fp_check.judge`): 기억 사례로 바로 결정 → 애매하면 유사 사례를 붙인 Gemma → 오탐이면 재확인. 오탐 확인이 같은 박스(같은 클래스, IoU 0.5 이상)를 이미 판정했으면 그대로 쓴다. 판단 불가(unsure)가 있는 사진은 제외한다. 사람·콘 초안 확인과 놓친 보호구 확인은 하지 않는다. Ollama 연결 실패는 실행 전체를 실패로 둔다 |
| 판별(CLAUDE, 선택) | Claude 헤드리스 | 사진 2장씩 판별 시트(번호 박스·초안 P1/C1·확대)와 예시 시트를 6장씩 `claude -p --safe-mode --tools Read`로 묻는다(동시 2개). 박스별 R·F·D, `drop`(사람·콘·장치가 아닌 것을 잡은 초안), `exclude`(D가 있거나 착용한 보호구·실제 사람을 놓친 사진) |
| 데이터셋·기억·사례 | 호스트 작업 | 제외하지 않은 사진으로 `.artifacts/ai-assets/datasets/auto-fp-YYYYMMDD`(6클래스, 같은 분 프레임은 한 split, 약 1/8 val, 묶음이 하나면 마지막 사진만 val, 2장 미만이면 만들지 않음)를 만들고, R·F 박스를 오탐 판단 기억(출처 `GEMMA`·`CLAUDE`, origin `auto-gemma/{fpCheckId}#{n}`)과 오탐 사례 평가(`scripts/fp_eval.py`, `judge` 필드)에 넣는다. Gemma가 기억 사례만으로 결정한 박스는 기존 사례의 복사라 기억에 넣지 않는다 |
| 등록·학습 | 중앙 | 데이터셋을 `local:`로 등록하고 판별한 사진을 `AUTO` 상태로 바꾼다. 지난 AUTO 학습 이후 데이터셋에 넣은 사진 합이 기준(기본 20장) 이상이면 AUTO 파이프라인을 만든다 |

| API | 인증 | 동작 |
|---|---|---|
| GET `/api/training/auto-pipeline` | 관리자 | `{settings:{enabled, runAt, minSamples, epochs, basePolicy, lastRunDate, lastResult, since, requestedAt, judge}, pendingPhotos, untrainedPhotos, running, runs(최근 7), nextRunAt, latestPipelineId, deployedModelId, deployedModelName, localDatasets}` |
| PUT `/api/training/auto-pipeline` | 관리자+CSRF | `{enabled, runAt:"HH:MM", minSamples(1~1000, 학습 시작 최소 판별 사진), epochs(1~100), basePolicy: DEPLOYED\|LATEST\|DEFAULT, judge?: GEMMA\|CLAUDE}`(judge 생략 시 유지) |
| POST `/api/training/auto-pipeline/run` | 관리자+CSRF | 지금 실행 요청(켜짐·시각 무관, 1분 안에 작업이 가져감) → 202 상태. 판별 중이면 409 `AUTO_RUNNING` |
| POST `/internal/ai/auto-pipeline/claim?deviceId=` | 워커 Bearer | 실행할 때가 아니면 204. 아니면 `{runId, triggerKind: SCHEDULE\|MANUAL, since, until, modelId, judge, items:[{id, batchId, capturedAt, deviceId, cameraId, reviewStatus, path, width, height, objects, gemmaVerdicts}]}`. `deviceId`는 검증용 범위 제한 |
| POST `/internal/ai/auto-pipeline/runs/{id}/finish` | 워커 Bearer | `{status: DONE\|SKIPPED\|FAILED, photos, judged(데이터셋에 넣은 사진), excluded, falseBoxes, realBoxes, memoryAdded, message, detail(JSON 문자열), dataset?:{name: auto-fp-YYYYMMDD[-n], yamlPath, classes, counts}, verdicts?:[{fpCheckId, verdicts(JSON 문자열)}]}` → 실행 기록. 없는 실행 404 `AUTO_RUN_NOT_FOUND`, 끝난 실행 409 `AUTO_RUN_FINISHED`, 경로가 `…/ai-assets/datasets/{name}/data.yaml`이 아니면 400 `INVALID_DATASET_PATH`, 클래스 표 불일치 400 `CLASS_MISMATCH`, 같은 이름 409 `DATASET_EXISTS` |

- 시작점: 성공·건너뜀이면 실행 구간 끝(`until`)으로 옮기고, 실패면 그대로 둬 같은 구간을 다음 실행이 다시 본다. 작업이 6시간 안에 끝을 알리지 않으면 실패로 둔다. 처음 시작점은 V39를 적용한 날 0시(KST)다.
- 판별한 사진: `review_status=AUTO`, `reviewed_by=auto-gemma|auto-claude`, `auto_verdicts`(`{judge, boxes:[{n, cls, score, box, source: model\|device, method, label: real\|false\|unsure, seen}], excluded, drop, note, dataset, split}`), `auto_run_id`. 오탐 확인 전이면 `DONE`으로 바꿔 오탐 확인을 건너뛰고(오류 칸 "자동 파이프라인 판별로 오탐 확인 생략"), 확인 중이었으면 결과가 와도 `AUTO`를 유지한다. 관리자 확인 대기와 영상 검색 "확인이 필요한 사진"에서 빠진다.
- 기억 출처 `GEMMA`(V40): 유사 사례 예시(RAG)로는 쓰지만, 기억만으로 바로 결정하는 근거(`fp_memory.decide`)에서는 뺀다. Gemma 오판이 기억을 거쳐 스스로 굳어지지 않게 하기 위해서다. 시드 API `POST /internal/ai/fp-memory/seed`는 선택 필드 `source`(`CLAUDE` 기본·`GEMMA`)를 받는다.
- 학습: 로컬 보강 데이터셋(`local:`, READY) 전체 + 베이스 정책(`DEPLOYED` 기본: 가장 최근 `APPLIED` 배포 모델, 없으면 `LATEST`→기본 모델)·epoch(기본 50)·신뢰도 0.6으로 `sourceKind=AUTO` 파이프라인을 만든다. 수집 이미지는 넣지 않는다. 이미 대기 중인 AUTO 파이프라인이 있으면 새로 만들지 않는다. 이름 추천은 그대로이고, 평가 점수와 관계없이 후보로 등록되며 배포는 관리자가 한다.
- 비용·시간: Gemma는 로컬이라 비용이 없다. 2026-10-21 시험(사진 8장)에서 대부분 기억으로 결정돼 23초 걸렸다. Claude를 고르면 `total_cost_usd` 합을 `detail.costUsd`에 남긴다(사진 6장 1회 $0.12). `CLAUDE_BIN`·`AUTO_FP_CLAUDE_MODEL`로 바꾼다. 작업 파일은 `.artifacts/auto-fp/`에 30일 보관한다.
- 평가 `fpCases`: 학습 평가가 판별 사례(`.artifacts/ai-assets/fp-eval/cases.jsonl`, 10/07·10/08·10/14 Claude 판별 255개 + 매일 자동 판별분)로 예전 오탐을 안 잡은 수(`falseCleared`)·실제 보호구를 잡은 수(`realFound`)를 베이스·후보별로 센다(조끼 0.4·안전모 0.8, IoU 0.3). 후보 학습 스냅샷 train에 없는 사진은 `heldOut`으로 따로 센다. 10/21부터 더해지는 사례는 Gemma 판정이라 정답이 보장되지 않는다. 참고값이며 배포 판정에는 쓰지 않는다.
