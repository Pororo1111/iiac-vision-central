#!/usr/bin/env python3
"""학습 파이프라인 재연 데모: 실제로 끝난 학습 실행의 기록을 시연용 파이프라인에 단계별로 옮겨 실제 관리자 화면이 진행을 그리게 한다.

실제 학습은 10시간 넘게 걸리므로 시연 영상에서는 이 기록을 몇 단계로 나눠 보여 주고 사이를 편집으로 압축한다.
학습 작업(training_tasks)을 만들지 않으므로 워커가 가져가지 않고, 학습 단계(RUN) 파이프라인은 서버 자동 진행 대상이 아니다.

setup             : 시연용 파이프라인·학습 실행(PREPARING) 생성, 외부 라벨 보정 0/N
label <n>         : 외부 라벨 보정 n장
dataset           : 데이터셋 조합 중
ready             : 학습 준비 중(DATASET_READY)
train <epoch>     : 학습 중, 원본 results.csv의 앞 epoch 행까지 보여 준다
evaluate          : 평가 중
finish            : 파이프라인을 원본 실행(평가·후보 등록·장치 적용 완료)에 연결하고 시연용 실행을 지운다
cleanup           : 시연용 파이프라인·실행·폴더 삭제(원본 실행은 건드리지 않는다)
실행: .venv/bin/python scripts/pipeline-replay-demo.py setup [--source <원본 실행 id>]
"""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from dev import PG, environment

RUNS = ROOT / '.artifacts/training-runs'
STATE = ROOT / '.artifacts/demo-media/pipeline-replay.json'
SOURCE = 'c091fb12-062b-444b-9a3b-cf587deee28a'  # 10/21 자동 파이프라인, 50 epoch 약 10.4시간, iot-jetson-001 적용
NAME = 'YOLO_HardNeg_PPE_재학습_데모'
# 평가 이후에만 생기는 값은 학습 중 화면에 보이지 않게 뺀다.
LATER = {'evaluation', 'modelSha256', 'modelStatus', 'releaseOverride', 'automation'}


def sql(statement, *values):
    """값은 psql 변수(:'v1' …)로 넘긴다."""
    args = [str(PG / 'psql'), '-v', 'ON_ERROR_STOP=1', '-At']
    for i, value in enumerate(values, 1):
        args += ['-v', f'v{i}={value}']
    return subprocess.run(args, input=statement, env=environment(), text=True, capture_output=True, check=True).stdout.strip()


def state():
    if not STATE.exists():
        raise SystemExit('setup을 먼저 실행하세요.')
    return json.loads(STATE.read_text())


def progress(run, step, current=0, total=0):
    folder = RUNS / run
    folder.mkdir(parents=True, exist_ok=True)
    (folder / 'progress.json').write_text(json.dumps({'step': step, 'state': 'RUNNING', 'current': current, 'total': total}))


def run_state(run, value, summary=None):
    if summary is None:
        sql("UPDATE training_runs SET state=:'v1',updated_at=now() WHERE id=:'v2'::uuid;", value, run)
    else:
        sql("UPDATE training_runs SET state=:'v1',summary=:'v3'::jsonb,updated_at=now() WHERE id=:'v2'::uuid;", value, run, summary)


def setup(source):
    if STATE.exists():
        cleanup()
    pipe, run = str(uuid.uuid4()), str(uuid.uuid4())
    sql(f"""BEGIN;
      INSERT INTO training_runs(id,name,state,snapshot,summary,base_model,external)
        SELECT :'v1'::uuid,:'v3','PREPARING',snapshot,'{{}}'::jsonb,base_model,external FROM training_runs WHERE id=:'v4'::uuid;
      INSERT INTO pipelines(id,name,source_kind,source,external,options,stage,run_id,sample_count,labeled_count,message,created_by,name_status)
        SELECT :'v2'::uuid,:'v3',source_kind,source,external,options,'RUN',:'v1'::uuid,sample_count,labeled_count,
          '학습 실행을 만들었습니다.',created_by,'DONE' FROM pipelines WHERE run_id=:'v4'::uuid ORDER BY created_at LIMIT 1;
      COMMIT;""", run, pipe, NAME, source)
    summary = json.loads(sql("SELECT summary::text FROM training_runs WHERE id=:'v1'::uuid;", source))
    total = sum(v.get('total', 0) for v in (summary.get('externalLabel') or {}).values())
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps({'pipeline': pipe, 'run': run, 'source': source, 'labelTotal': total}))
    progress(run, 'external-label', 0, total)
    print(json.dumps({'pipeline': pipe, 'run': run, 'labelTotal': total}, ensure_ascii=False))


def training_summary(s):
    summary = json.loads(sql("SELECT summary::text FROM training_runs WHERE id=:'v1'::uuid;", s['source']))
    return json.dumps({k: v for k, v in summary.items() if k not in LATER}, ensure_ascii=False)


def train(s, epochs):
    source = next((RUNS / s['source'] / 'training').glob('*/results.csv'))
    lines = [line for line in source.read_text().splitlines() if line.strip()]
    target = RUNS / s['run'] / 'training' / 'replay' / 'results.csv'
    target.parent.mkdir(parents=True, exist_ok=True)
    (target.parent / 'results.tmp').write_text('\n'.join(lines[:1 + epochs]) + '\n')
    (target.parent / 'results.tmp').replace(target)
    progress(s['run'], 'train')
    run_state(s['run'], 'TRAINING', training_summary(s))


def finish(s):
    sql("""BEGIN;
      UPDATE pipelines SET run_id=:'v1'::uuid,updated_at=now() WHERE id=:'v2'::uuid;
      DELETE FROM training_runs WHERE id=:'v3'::uuid; COMMIT;""", s['source'], s['pipeline'], s['run'])
    shutil.rmtree(RUNS / s['run'], ignore_errors=True)


def cleanup():
    if not STATE.exists():
        print('시연용 파이프라인이 없습니다.')
        return
    s = json.loads(STATE.read_text())
    sql("""BEGIN;
      DELETE FROM pipelines WHERE id=:'v1'::uuid;
      DELETE FROM training_runs WHERE id=:'v2'::uuid AND id<>:'v3'::uuid; COMMIT;""", s['pipeline'], s['run'], s['source'])
    shutil.rmtree(RUNS / s['run'], ignore_errors=True)
    STATE.unlink()
    print('시연용 파이프라인을 삭제했습니다.')


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('command', choices=['setup', 'label', 'dataset', 'ready', 'train', 'evaluate', 'finish', 'cleanup'])
    parser.add_argument('value', nargs='?', type=int, default=0)
    parser.add_argument('--source', default=SOURCE)
    args = parser.parse_args()
    if args.command == 'setup':
        return setup(args.source)
    if args.command == 'cleanup':
        return cleanup()
    s = state()
    if args.command == 'label':
        progress(s['run'], 'external-label', min(args.value, s['labelTotal']), s['labelTotal'])
    elif args.command == 'dataset':
        progress(s['run'], 'dataset')
    elif args.command == 'ready':
        run_state(s['run'], 'DATASET_READY', training_summary(s))
    elif args.command == 'train':
        train(s, args.value)
    elif args.command == 'evaluate':
        progress(s['run'], 'evaluate')
        run_state(s['run'], 'EVALUATING')
    elif args.command == 'finish':
        finish(s)


if __name__ == '__main__':
    main()
