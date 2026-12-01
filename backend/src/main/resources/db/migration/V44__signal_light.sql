-- 관제실 경광등 노랑과 IoT 합산 신호등 색(2026-11-08). 보드 펌웨어 beacon-3: GP20 빨강·GP19 노랑·GP18 초록.
-- IoT는 heartbeat 선택 필드 signalLight로 카메라 침입·라이다 stage를 합친 색(빨강 > 노랑 > 초록)과 소스별 값을 보낸다.
-- 중앙은 장치별 마지막 보고를 저장하고, 모든 장치 중 가장 높은 색 하나만 켠다(docs/API.md 관제실 경광등 색 절).
CREATE TABLE device_signal_lights (
  device_id varchar(64) PRIMARY KEY REFERENCES devices(device_id) ON DELETE CASCADE,
  color varchar(8) NOT NULL CHECK (color IN ('GREEN','YELLOW','RED')),
  workers_only boolean NOT NULL DEFAULT false,
  reason varchar(40),
  -- [{type, id, state, color, stage?, directionDeg?, distanceMm?}]
  sources jsonb NOT NULL DEFAULT '[]',
  -- 이 색이 된 시각(같은 색이 이어지면 유지, 관리자 끄기 비교용)
  since timestamptz NOT NULL,
  reported_at timestamptz NOT NULL
);

ALTER TABLE beacon_state ADD COLUMN yellow_state varchar(8) NOT NULL DEFAULT 'UNKNOWN'
  CHECK (yellow_state IN ('ON','OFF','UNKNOWN'));
ALTER TABLE beacon_log DROP CONSTRAINT beacon_log_color_check;
ALTER TABLE beacon_log ADD CONSTRAINT beacon_log_color_check CHECK (color IN ('RED','YELLOW','GREEN'));
