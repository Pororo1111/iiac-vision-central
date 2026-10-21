-- 자동 파이프라인 재설계(2026-10-21). 매일 정해진 시각(기본 18:00 KST)에 호스트 작업(ai-worker/auto_fp.py)이
-- 지난 실행 이후의 오탐 의심 사진(fp_checks)을 Claude 헤드리스로 박스별 판별하고, 날짜별 보강 데이터셋(local:)·
-- 오탐 판단 기억(CLAUDE)을 만든 뒤, 중앙이 로컬 보강 데이터셋 전체로 AUTO 학습을 시작한다.
-- 수집 이미지(training_samples)를 베이스 모델 초안 라벨로 학습하던 이전 경로는 쓰지 않는다(모델 오탐이 정답으로 들어감).

ALTER TABLE auto_pipeline_settings
  -- 다음 실행이 판별할 촬영 시각 시작점(처음에는 적용한 날 0시 KST). 실행이 끝나면 그 실행의 끝 시각으로 옮긴다.
  ADD COLUMN since timestamptz,
  -- 관리자 '지금 실행' 요청 시각. 작업이 가져가면 비운다.
  ADD COLUMN requested_at timestamptz;
ALTER TABLE auto_pipeline_settings DROP CONSTRAINT auto_pipeline_settings_base_policy_check;
ALTER TABLE auto_pipeline_settings ADD CONSTRAINT auto_pipeline_settings_base_policy_check
  CHECK (base_policy IN ('LATEST', 'DEFAULT', 'DEPLOYED'));
-- min_samples는 이제 'AUTO 학습을 시작할 최소 판별 사진 수'다. 미달인 날도 판별·데이터셋·기억은 쌓고 학습만 다음으로 미룬다.
UPDATE auto_pipeline_settings SET enabled = false, run_at = '18:00', min_samples = 20, epochs = 50, base_policy = 'DEPLOYED',
  since = date_trunc('day', now() AT TIME ZONE 'Asia/Seoul') AT TIME ZONE 'Asia/Seoul', last_run_date = NULL, last_result = NULL, updated_at = now() WHERE id = 1;

-- 하루 한 번(또는 관리자 요청) 실행 기록. 판별·데이터셋·기억·학습 시작 결과를 남긴다.
CREATE TABLE auto_fp_runs (
  id uuid PRIMARY KEY,
  status varchar(10) NOT NULL DEFAULT 'RUNNING' CHECK (status IN ('RUNNING', 'DONE', 'SKIPPED', 'FAILED')),
  trigger_kind varchar(10) NOT NULL CHECK (trigger_kind IN ('SCHEDULE', 'MANUAL')),
  -- 판별 대상 촬영 시각 [since, until)
  since timestamptz NOT NULL,
  until timestamptz NOT NULL,
  -- 초안 라벨을 만든 모델(그때 장치에 적용된 모델)
  model_id uuid,
  photos integer,
  judged integer,
  excluded integer,
  false_boxes integer,
  real_boxes integer,
  memory_added integer,
  external_id uuid REFERENCES external_datasets(id) ON DELETE SET NULL,
  pipeline_id uuid REFERENCES pipelines(id) ON DELETE SET NULL,
  message varchar(500),
  -- 판별 호출 수·비용 등 참고 정보
  detail jsonb,
  started_at timestamptz NOT NULL DEFAULT now(),
  finished_at timestamptz
);
CREATE INDEX auto_fp_runs_recent ON auto_fp_runs(started_at DESC, id);
-- 동시에 하나만 실행한다.
CREATE UNIQUE INDEX auto_fp_runs_one_running ON auto_fp_runs((true)) WHERE status = 'RUNNING';

-- Claude가 판별한 오탐 의심 사진. 관리자 확인 대기(PENDING)에서 빠진다.
ALTER TABLE fp_checks DROP CONSTRAINT fp_checks_review_status_check;
ALTER TABLE fp_checks ADD CONSTRAINT fp_checks_review_status_check
  CHECK (review_status IN ('NOT_NEEDED', 'PENDING', 'APPROVED', 'REJECTED', 'CLAUDE'));
ALTER TABLE fp_checks ADD COLUMN auto_run_id uuid REFERENCES auto_fp_runs(id) ON DELETE SET NULL;
-- Claude 판별: {"boxes":[{"cls","box","score","label":"real|false"}],"excluded":bool,"reason"}. box는 원본 기준 0~1.
ALTER TABLE fp_checks ADD COLUMN claude_verdicts jsonb;
