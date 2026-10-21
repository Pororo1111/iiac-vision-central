"""자동 파이프라인(V39) 계약을 실제 PostgreSQL·실행 중인 중앙으로 검증한다. Claude·YOLO는 부르지 않고 작업 API를 직접 호출한다.

- 켜져 있지 않고 요청도 없으면 작업이 없다(204). 관리자 '지금 실행' 요청이 있으면 실행 기록을 만들고 판별할 오탐 의심 사진
  (원본 경로·장치 객체 포함)을 돌려주며, 실행 중에는 다음 작업·요청을 막는다.
- 실패로 끝나면 다음 시작점(since)을 옮기지 않는다. 성공이면 실행 구간 끝으로 옮긴다.
- 결과의 데이터셋은 .artifacts/ai-assets/datasets/{name}/data.yaml만 local:로 등록하고(중복 409, 다른 경로 400),
  판별한 사진은 관리자 확인 대기에서 빠진다(AUTO). 판별 사진이 기준 수 미만이면 학습하지 않고, 이상이면 로컬 보강 데이터셋 전체로
  AUTO 파이프라인을 만든다(검증은 바로 취소해 학습이 시작되지 않게 한다).
- 관리자 API는 세션+CSRF, 작업 API는 워커 Bearer가 필요하다.

실행: .venv/bin/python tests/auto_pipeline.py (CENTRAL_TEST_URL·CENTRAL_INTERNAL_URL로 대상 변경).
설정 싱글턴을 바꾸므로 실행 중인 판별 작업(dev.py autofp)이 요청을 먼저 가져갈 수 있다. 판별 시각 밖에서 실행한다.
검증 장치·실행 기록·데이터셋 행과 폴더·파이프라인은 종료 시 지우고 설정은 원래 값으로 되돌린다.
"""
import json
import shutil
import sys
import unittest
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from detection_snapshots import START, person, raw  # noqa: E402
import fp_checks  # noqa: E402
from fp_checks import INTERNAL, VEST, sql, worker  # noqa: E402
from local_fixtures import ROOT  # noqa: E402

DATASETS = ROOT / '.artifacts/ai-assets/datasets'
SETTINGS = 'enabled,run_at,min_samples,epochs,base_policy,last_run_date,last_result,since,requested_at,judge'


class AutoPipeline(fp_checks.FpChecks):
    test_enqueue_only_ppe_frames = test_completion_sets_review_status = test_approve_writes_dataset_and_registers = None
    test_reject_and_admin_views = test_worker_auth_and_lease = None

    def setUp(self):
        super().setUp()
        self.assertEqual(sql("SELECT count(*) FROM auto_fp_runs WHERE status='RUNNING'"), '0', '실행 중인 자동 판별이 있어 검증하지 않습니다.')
        saved = sql(f"SELECT row_to_json(t) FROM (SELECT {SETTINGS} FROM auto_pipeline_settings WHERE id=1) t")
        self.runs_before = set(sql("SELECT id FROM auto_fp_runs").splitlines())
        self.folders, self.pipelines = [], []
        self.addCleanup(self.restore, json.loads(saved))
        sql(f"UPDATE auto_pipeline_settings SET enabled=false,requested_at=NULL,min_samples=1000,since='{START.isoformat()}'::timestamptz - interval '1 day' WHERE id=1")

    def restore(self, saved):
        for pipeline in self.pipelines:
            sql(f"DELETE FROM pipelines WHERE id='{pipeline}' AND stage='CANCELLED' AND run_id IS NULL")
        runs = [r for r in sql("SELECT id FROM auto_fp_runs").splitlines() if r not in self.runs_before]
        for run in runs:
            sql(f"UPDATE fp_checks SET auto_run_id=NULL WHERE auto_run_id='{run}'")
            sql(f"DELETE FROM auto_fp_runs WHERE id='{run}'")
        for folder in self.folders:
            sql(f"DELETE FROM external_datasets WHERE url='local:{folder.name}'")
            shutil.rmtree(folder, ignore_errors=True)
        values = ','.join(f"{k}=" + ('NULL' if saved[k] is None else "'" + str(saved[k]).replace("'", "''") + "'") for k in SETTINGS.split(','))
        sql(f"UPDATE auto_pipeline_settings SET {values} WHERE id=1")

    def ready(self, count=2):
        """검증 장치에 조끼가 있는 원본 프레임을 보내고 Gemma 확인까지 마친 fp_checks id 목록."""
        return [self.judged([person(), VEST], [{'index': 1, 'verdict': 'false', 'seen': '셔츠', 'reason': ''}], i) for i in range(count)]

    def take(self):
        return worker('/auto-pipeline/claim?deviceId=' + self.fixture.id)

    def request_now(self):
        sql("UPDATE auto_pipeline_settings SET requested_at=now() WHERE id=1")

    def dataset(self, name):
        folder = DATASETS / name
        for sub in ('images/train', 'images/val'):
            (folder / sub).mkdir(parents=True, exist_ok=True)
        (folder / 'data.yaml').write_text('path: x\n', encoding='utf-8')
        self.folders.append(folder)
        return {'name': name, 'yamlPath': str(folder / 'data.yaml'), 'classes': ['person', 'safety_vest', 'traffic_cone', 'hard_hat',
                                                                                 'signal_tower', 'smart_cone'],
                'counts': json.dumps({'train': 1, 'val': 1, 'test': 0, 'boxes': 2})}

    def verdicts(self, checks):
        return [{'fpCheckId': c, 'verdicts': json.dumps({'boxes': [{'n': 1, 'cls': 'safety_vest', 'label': 'false'}], 'excluded': False})}
                for c in checks]

    def finish(self, run, body):
        return worker(f'/auto-pipeline/runs/{run}/finish', body)

    def test_claim_needs_request_and_failure_keeps_since(self):
        checks = self.ready(2)
        since = sql("SELECT since FROM auto_pipeline_settings WHERE id=1")
        self.assertEqual(self.take()[0], 204)
        self.request_now()
        code, job = self.take()
        self.assertEqual(code, 200, job)
        self.assertEqual(job['triggerKind'], 'MANUAL')
        self.assertEqual(job['judge'], sql('SELECT judge FROM auto_pipeline_settings WHERE id=1'))
        self.assertEqual(sorted(i['id'] for i in job['items']), sorted(checks))
        item = job['items'][0]
        self.assertTrue(Path(item['path']).is_file())
        self.assertEqual([o['cls'] for o in item['objects']], ['person', 'safety_vest'])
        self.assertEqual(sql("SELECT requested_at IS NULL FROM auto_pipeline_settings WHERE id=1"), 't')
        # 실행 중에는 다음 작업도, 관리자 요청도 받지 않는다.
        self.request_now()
        self.assertEqual(self.take()[0], 204)
        code, result = self.admin.call('POST', '/training/auto-pipeline/run', {}, self.admin.csrf())
        self.assertEqual((code, result.get('error')), (409, 'AUTO_RUNNING'))
        sql("UPDATE auto_pipeline_settings SET requested_at=NULL WHERE id=1")
        code, run = self.finish(job['runId'], {'status': 'FAILED', 'message': '검증 실패'})
        self.assertEqual((code, run['status']), (200, 'FAILED'))
        self.assertEqual(sql("SELECT since FROM auto_pipeline_settings WHERE id=1"), since)
        self.assertEqual(self.finish(job['runId'], {'status': 'FAILED', 'message': '다시'})[0], 409)
        self.assertEqual(sql(f"SELECT DISTINCT review_status FROM fp_checks WHERE device_id='{self.fixture.id}'"), 'PENDING')

    def test_finish_registers_dataset_and_marks_reviewed(self):
        checks = self.ready(2)
        self.request_now()
        job = self.take()[1]
        name = f'auto-fp-2999{uuid.uuid4().int % 10000:04d}'
        body = {'status': 'DONE', 'photos': 2, 'judged': 2, 'excluded': 0, 'falseBoxes': 2, 'realBoxes': 0, 'memoryAdded': 2,
                'message': '검증 판별', 'detail': json.dumps({'claudeCalls': 1}), 'dataset': self.dataset(name), 'verdicts': self.verdicts(checks)}
        wrong = {**body, 'dataset': {**body['dataset'], 'yamlPath': '/tmp/' + name + '/data.yaml'}}
        self.assertEqual(self.finish(job['runId'], wrong)[1].get('error'), 'INVALID_DATASET_PATH')
        code, run = self.finish(job['runId'], body)
        self.assertEqual((code, run['status'], run['judged']), (200, 'DONE', 2), run)
        self.assertEqual(sql(f"SELECT status, name, counts->>'train', classes->>5, mapping->>5 FROM external_datasets WHERE id='{run['externalId']}'"),
                         f'READY|{name}|1|smart_cone|5')
        self.assertEqual(sql(f"SELECT DISTINCT review_status || '|' || reviewed_by || '|' || (auto_verdicts->'boxes'->0->>'label') FROM fp_checks "
                             f"WHERE device_id='{self.fixture.id}'"), 'AUTO|auto-gemma|false')
        self.assertEqual(sql("SELECT since FROM auto_pipeline_settings WHERE id=1"), sql(f"SELECT until FROM auto_fp_runs WHERE id='{run['id']}'"))
        self.assertIn('학습 대기', sql("SELECT last_result FROM auto_pipeline_settings WHERE id=1"))
        self.assertIsNone(run['pipelineId'])
        # 같은 이름은 다시 등록하지 않는다.
        self.request_now()
        again = self.take()
        self.assertEqual(again[0], 200)
        self.assertEqual(again[1]['items'], [])
        self.assertEqual(self.finish(again[1]['runId'], {**body, 'verdicts': []})[1].get('error'), 'DATASET_EXISTS')
        self.assertEqual(self.finish(again[1]['runId'], {'status': 'SKIPPED', 'message': '없음'})[0], 200)

    def test_enough_photos_start_auto_training(self):
        checks = self.ready(2)
        sql("UPDATE auto_pipeline_settings SET min_samples=1,base_policy='DEPLOYED',epochs=7 WHERE id=1")
        self.request_now()
        job = self.take()[1]
        name = f'auto-fp-2998{uuid.uuid4().int % 10000:04d}'
        code, run = self.finish(job['runId'], {'status': 'DONE', 'photos': 2, 'judged': 2, 'excluded': 0, 'falseBoxes': 2, 'realBoxes': 0,
                                               'memoryAdded': 0, 'message': '검증 판별', 'dataset': self.dataset(name),
                                               'verdicts': self.verdicts(checks)})
        self.assertEqual(code, 200, run)
        pipeline = run['pipelineId']
        self.assertIsNotNone(pipeline, run)
        self.pipelines.append(pipeline)
        # 학습 실행이 생기기 전에 바로 취소한다(이름 추천을 기다리는 동안은 학습 실행을 만들지 않는다).
        self.assertEqual(self.admin.call('POST', f'/training/pipelines/{pipeline}/cancel', {}, self.admin.csrf())[0], 200)
        row = sql(f"SELECT source_kind, stage, run_id IS NULL, options->>'epochs', options->>'baseModel' FROM pipelines WHERE id='{pipeline}'").split('|')
        self.assertEqual(row[:4], ['AUTO', 'CANCELLED', 't', '7'])
        deployed = sql("SELECT model_id FROM model_deployments WHERE status='APPLIED' ORDER BY updated_at DESC,id LIMIT 1")
        if deployed:
            self.assertEqual(row[4], 'release:' + deployed)
        local = set(sql("SELECT id FROM external_datasets WHERE url LIKE 'local:%' AND status='READY'").splitlines())
        chosen = {e['id'] for e in json.loads(sql(f"SELECT external FROM pipelines WHERE id='{pipeline}'"))}
        self.assertEqual(chosen, local)
        self.assertIn(run['externalId'], chosen)
        self.assertIn('자동 학습 시작', run['message'])

    def test_unchecked_photos_do_not_wait_for_gemma(self):
        # Gemma 확인 전(QUEUED)·확인 중(RUNNING) 사진도 판별한다. 대기 사진은 Gemma를 건너뛰고, 확인 중 사진은 결과가 와도 AUTO를 유지한다.
        self.send([person(), VEST], 0)
        self.send([person(), VEST], 1)
        running = fp_checks.FpChecks.claim(self)
        queued = sql(f"SELECT id FROM fp_checks WHERE device_id='{self.fixture.id}' AND status='QUEUED'")
        self.request_now()
        job = self.take()[1]
        self.assertEqual(sorted(i['id'] for i in job['items']), sorted([running['id'], queued]))
        name = f'auto-fp-2997{uuid.uuid4().int % 10000:04d}'
        code, run = self.finish(job['runId'], {'status': 'DONE', 'photos': 2, 'judged': 2, 'excluded': 0, 'falseBoxes': 2, 'realBoxes': 0,
                                               'memoryAdded': 0, 'message': '검증 판별', 'dataset': self.dataset(name),
                                               'verdicts': self.verdicts([running['id'], queued])})
        self.assertEqual(code, 200, run)
        self.assertEqual(sql(f"SELECT status, review_status, error FROM fp_checks WHERE id='{queued}'"), 'DONE|AUTO|자동 파이프라인 판별로 오탐 확인 생략')
        self.assertEqual(sql(f"SELECT status, review_status FROM fp_checks WHERE id='{running['id']}'"), 'RUNNING|AUTO')
        code, result = worker(f"/fp-checks/{running['id']}/complete", {'leaseToken': running['leaseToken'], 'model': 'gemma4:12b', 'promptVersion': 'fp-v5',
                              'elapsedMs': 10, 'verdicts': [{'index': 1, 'verdict': 'false', 'seen': '셔츠', 'reason': ''}]})
        self.assertEqual(code, 200, result)
        self.assertEqual(sql(f"SELECT status, review_status, false_count FROM fp_checks WHERE id='{running['id']}'"), 'DONE|AUTO|1')

    def test_admin_status_and_auth(self):
        code, status = self.admin.call('GET', '/training/auto-pipeline')
        self.assertEqual(code, 200)
        for key in ('settings', 'pendingPhotos', 'untrainedPhotos', 'runs', 'nextRunAt', 'localDatasets'):
            self.assertIn(key, status)
        code, status = self.admin.call('PUT', '/training/auto-pipeline', {'enabled': False, 'runAt': '18:00', 'minSamples': 20, 'epochs': 50,
                                                                           'basePolicy': 'DEPLOYED'}, self.admin.csrf())
        self.assertEqual((code, status['settings']['basePolicy'], status['settings']['runAt'][:5]), (200, 'DEPLOYED', '18:00'))
        # 판별자: 생략하면 그대로, GEMMA·CLAUDE만 받는다.
        for judge in ('CLAUDE', 'GEMMA'):
            code, status = self.admin.call('PUT', '/training/auto-pipeline', {'enabled': False, 'runAt': '18:00', 'minSamples': 20, 'epochs': 50,
                                                                               'basePolicy': 'DEPLOYED', 'judge': judge}, self.admin.csrf())
            self.assertEqual((code, status['settings']['judge']), (200, judge))
        self.assertEqual(self.admin.call('PUT', '/training/auto-pipeline', {'enabled': False, 'runAt': '18:00', 'minSamples': 20, 'epochs': 50,
                                                                            'basePolicy': 'DEPLOYED', 'judge': 'GPT'}, self.admin.csrf())[0], 400)
        self.assertEqual(self.admin.call('PUT', '/training/auto-pipeline', {'enabled': False, 'runAt': '18:00', 'minSamples': 20, 'epochs': 50,
                                                                            'basePolicy': 'OTHER'}, self.admin.csrf())[0], 400)
        code, status = self.admin.call('POST', '/training/auto-pipeline/run', {}, self.admin.csrf())
        self.assertEqual(code, 202)
        self.assertIsNotNone(status['settings']['requestedAt'])
        sql("UPDATE auto_pipeline_settings SET requested_at=NULL WHERE id=1")
        self.assertIn(raw('POST', INTERNAL + '/auto-pipeline/claim', b'{}', {'Content-Type': 'application/json'})[0], (401, 403))
        self.assertEqual(self.admin.call('POST', '/training/auto-pipeline/run', {})[0], 403)


if __name__ == '__main__':
    unittest.main(verbosity=2)
