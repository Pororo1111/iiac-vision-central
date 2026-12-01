-- 침입 경광등(2026-10-31). 경광등은 중앙 Mac에 USB로 연결된 Pico 릴레이 보드다(시리얼 ON/OFF/STATUS).
-- 켤지 여부는 Spring이 열린 침입(INTRUSION_START 뒤 END 없음)으로 계산하고, 호스트 워커 ai-worker/beacon.py가 보드에 적용한 뒤
-- 실제 상태를 보고한다. 행은 하나(id=1)다.
CREATE TABLE beacon_state (
  id smallint PRIMARY KEY CHECK (id = 1),
  state varchar(8) NOT NULL DEFAULT 'UNKNOWN' CHECK (state IN ('ON','OFF','UNKNOWN')),
  connected boolean NOT NULL DEFAULT false,
  enabled boolean NOT NULL DEFAULT false,
  port varchar(200),
  last_error varchar(500),
  reported_at timestamptz,
  -- 관리자 끄기: 이 시각까지 받은 침입 시작은 무시한다(다음 침입이 오면 다시 켠다).
  silenced_at timestamptz,
  silenced_by varchar(120)
);
INSERT INTO beacon_state(id) VALUES (1);

-- 실제 켜짐·꺼짐 변화 기록(워커 보고 기준).
CREATE TABLE beacon_log (
  id bigserial PRIMARY KEY,
  at timestamptz NOT NULL DEFAULT now(),
  state varchar(8) NOT NULL CHECK (state IN ('ON','OFF','UNKNOWN')),
  reason varchar(300) NOT NULL,
  event_id uuid
);
CREATE INDEX beacon_log_at_idx ON beacon_log (at DESC, id DESC);

-- 침입 시작·종료 짝 찾기와 열린 침입 계산용.
CREATE INDEX events_intrusion_zone_idx ON events (device_id, camera_id, zone_id, occurred_at)
  WHERE type IN ('INTRUSION_START','INTRUSION_END');
