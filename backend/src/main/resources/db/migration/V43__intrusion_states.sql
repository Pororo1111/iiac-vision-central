-- heartbeat 카메라별 현재 침입 상태(2026-10-31, 선택 필드 intrusionStates). IoT는 영역 재탐색·결과 끊김 등 판정을 신뢰할 수
-- 없을 때 INTRUSION_END를 보내지 않으므로, 경광등은 이 현재 상태로 빨강을 바로 끄고(START가 늦어도) 켠다.
-- devices.intrusion_states_at: 이 필드를 담은 마지막 heartbeat 시각(필드를 보내는 장치인지 판별).
ALTER TABLE devices ADD COLUMN intrusion_states_at timestamptz;

CREATE TABLE intrusion_states (
  device_id varchar(64) NOT NULL REFERENCES devices(device_id) ON DELETE CASCADE,
  camera_id varchar(64) NOT NULL,
  zone_id varchar(64) NOT NULL,
  state varchar(12) NOT NULL CHECK (state IN ('INTRUSION','CLEAR','UNKNOWN')),
  -- 이 상태가 된 시각(같은 상태가 이어지면 유지)
  since timestamptz NOT NULL,
  reported_at timestamptz NOT NULL,
  PRIMARY KEY (device_id, camera_id, zone_id)
);
