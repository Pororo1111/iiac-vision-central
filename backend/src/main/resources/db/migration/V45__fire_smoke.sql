-- 구간 판정에 화재(불꽃)·연기 여부를 더한다(프롬프트 segment-v7).
-- 사람이 없는 장면이어도 탐지 배치의 선택 필드 sceneCheck=true면 Gemma가 화재·연기를 판정한다.
-- 검색 조건 fire=true는 fire, smoke=true는 smoke 구간을 찾고 둘 다 있으면 어느 하나라도 해당하는 구간이다.
ALTER TABLE observations ADD COLUMN fire boolean, ADD COLUMN smoke boolean;
