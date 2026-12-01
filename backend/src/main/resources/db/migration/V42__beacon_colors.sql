-- 경광등 색 구분(2026-10-31). 보드 펌웨어 beacon-2: GP20 빨강·GP18 초록.
-- 평소(감시 중인 장치가 있고 열린 침입 없음) 초록, 비작업자 침입이면 빨강, 확인 불가(감시 장치 없음)면 모두 끈다.
-- beacon_state.state는 빨강의 실제 상태로 두고 초록 상태를 따로 둔다.
ALTER TABLE beacon_state ADD COLUMN green_state varchar(8) NOT NULL DEFAULT 'UNKNOWN'
  CHECK (green_state IN ('ON','OFF','UNKNOWN'));
ALTER TABLE beacon_log ADD COLUMN color varchar(8) NOT NULL DEFAULT 'RED' CHECK (color IN ('RED','GREEN'));
