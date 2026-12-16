-- 경광등 일시정지(2026-12-16): 관리자가 정한 시각까지 세 색을 모두 끄고, 시각이 지나면 자동으로 원래 규칙으로 돌아간다.
ALTER TABLE beacon_state ADD COLUMN paused_until timestamptz;
ALTER TABLE beacon_state ADD COLUMN paused_by varchar(120);
