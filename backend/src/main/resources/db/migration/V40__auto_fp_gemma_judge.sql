-- 자동 파이프라인 판별자 선택(2026-10-21). 사용자 요청으로 기본 판별을 Claude 헤드리스에서 Gemma(오탐 확인 fp-v5:
-- 기억 → 유사 사례 RAG → Gemma 재확인)로 바꾸고, Claude는 설정으로 다시 고를 수 있게 둔다.
ALTER TABLE auto_pipeline_settings
  ADD COLUMN judge varchar(8) NOT NULL DEFAULT 'GEMMA' CHECK (judge IN ('GEMMA', 'CLAUDE'));
ALTER TABLE auto_fp_runs ADD COLUMN judge varchar(8);

-- 판별자와 무관한 이름으로 바꾼다: 자동 판별한 오탐 의심 사진은 review_status AUTO, 판정은 auto_verdicts(judge 포함).
ALTER TABLE fp_checks DROP CONSTRAINT fp_checks_review_status_check;
UPDATE fp_checks SET review_status = 'AUTO' WHERE review_status = 'CLAUDE';
ALTER TABLE fp_checks ADD CONSTRAINT fp_checks_review_status_check
  CHECK (review_status IN ('NOT_NEEDED', 'PENDING', 'APPROVED', 'REJECTED', 'AUTO'));
ALTER TABLE fp_checks RENAME COLUMN claude_verdicts TO auto_verdicts;

-- Gemma가 자동 판별한 박스도 기억한다(출처 GEMMA). 유사 사례(RAG) 예시로만 쓰고, 기억만으로 바로 결정하는 근거에서는 뺀다
-- (ai-worker/fp_memory.py decide). Gemma 오판이 기억을 통해 스스로 굳어지지 않게 하기 위해서다.
ALTER TABLE fp_memory DROP CONSTRAINT fp_memory_source_check;
ALTER TABLE fp_memory ADD CONSTRAINT fp_memory_source_check CHECK (source IN ('CLAUDE', 'ADMIN', 'GEMMA'));
