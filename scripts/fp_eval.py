"""오탐 사례 평가(2026-10-21). Claude가 박스별로 판별한 보호구 검출 사례를 모아, 모델이 예전 오탐을 이제 잡지 않는지·
실제 보호구는 계속 잡는지를 개수로 센다. 학습 평가(scripts/train-test-video.py evaluate)의 `fpCases`로 남는다.

사례(.artifacts/ai-assets/fp-eval/cases.jsonl, 한 줄에 박스 하나):
  origin: 고유 식별자(오탐 판단 기억 origin과 같음), image: fp-eval/images 아래 파일 이름, cls: hard_hat|safety_vest,
  label: real|false, box: 원본 기준 0~1 [x1,y1,x2,y2], date: 촬영일(YYYYMMDD),
  datasetId·datasetName: 이 사진이 들어간 로컬 보강 데이터셋(없으면 학습에 쓰지 않은 사진), split: 그 데이터셋의 split.
판정: 같은 클래스 검출이 IoU 0.3 이상 겹치면 '잡음'. 오탐 사례는 안 잡으면 해결, 정탐 사례는 잡으면 정답이다.
기준 신뢰도는 IoT 작업자 판정과 같은 조끼 0.4·안전모 0.8이다(scripts/zone_rules.py).
학습 미사용: 평가하는 후보의 학습 스냅샷 train에 그 사진이 없는 사례(같은 날 연속 프레임이라 완전한 독립 표본은 아니다).

실행:
  .venv/bin/python scripts/fp_eval.py build              # 10/07·10/08·10/14 Claude 판별 사례로 처음 만들기(이미 있으면 건너뜀)
  .venv/bin/python scripts/fp_eval.py report --model A.pt --model B.pt [--train-dir 실행/combined-dataset/images/train]
"""
import argparse
import hashlib
import importlib.util
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FP_EVAL = ROOT / '.artifacts' / 'ai-assets' / 'fp-eval'
CASES = FP_EVAL / 'cases.jsonl'
IMAGES = FP_EVAL / 'images'
DATASETS = ROOT / '.artifacts' / 'ai-assets' / 'datasets'
THRESHOLDS = {'safety_vest': 0.4, 'hard_hat': 0.8}
IOU = 0.3


def iou(a, b):
    x1, y1, x2, y2 = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    return inter / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter + 1e-9)


def load():
    if not CASES.is_file():
        return []
    return [json.loads(line) for line in CASES.read_text(encoding='utf-8').splitlines() if line.strip()]


def append(cases):
    """origin이 이미 있으면 건너뛴다. 사진은 fp-eval/images로 복사한 뒤 쓴다(원본 보존 기한과 무관하게 남도록)."""
    known = {case['origin'] for case in load()}
    IMAGES.mkdir(parents=True, exist_ok=True)
    added = 0
    with CASES.open('a', encoding='utf-8') as out:
        for case in cases:
            if case['origin'] in known:
                continue
            source = Path(case.pop('source_path'))
            target = IMAGES / case['image']
            if not target.exists():
                shutil.copy2(source, target)
            out.write(json.dumps(case, ensure_ascii=False) + '\n')
            known.add(case['origin'])
            added += 1
    return added


def trained(case, train_names):
    """후보 학습 스냅샷의 train에 이 사진이 있었는지. 로컬 보강 데이터셋 사진은 rf_{id 앞 8자}_{이름}으로 들어간다."""
    if not case.get('datasetId') or train_names is None:
        return False
    return f"rf_{case['datasetId'][:8]}_{case['datasetName']}" in train_names


def evaluate(models, device='mps', train_names=None, cases=None):
    """models: {이름: 가중치 경로}. train_names: 후보 train 이미지 파일 이름 집합(없으면 학습 미사용 구분을 하지 않음)."""
    from PIL import Image
    from ultralytics import YOLO
    cases = load() if cases is None else cases
    if not cases:
        return None
    held = [not trained(case, train_names) for case in cases]
    result = {'thresholds': THRESHOLDS, 'iou': IOU, 'cases': {}, 'models': {}}
    for group, keep in (('all', [True] * len(cases)), ('heldOut', held)):
        result['cases'][group] = {label: sum(1 for c, k in zip(cases, keep) if k and c['label'] == label) for label in ('false', 'real')}
    result['cases']['classes'] = {cls: {label: sum(1 for c in cases if c['cls'] == cls and c['label'] == label) for label in ('false', 'real')}
                                  for cls in THRESHOLDS}
    images = sorted({case['image'] for case in cases})
    for name, weights in models.items():
        model = YOLO(str(weights))
        names = model.names
        found = {}
        for start in range(0, len(images), 16):
            batch = images[start:start + 16]
            frames = [Image.open(IMAGES / image).convert('RGB') for image in batch]
            for image, frame, r in zip(batch, frames, model.predict(frames, conf=min(THRESHOLDS.values()), imgsz=640, device=device, verbose=False)):
                w, h = frame.size
                found[image] = [(names[int(b.cls)], float(b.conf), [v / s for v, s in zip(b.xyxy[0].tolist(), (w, h, w, h))]) for b in r.boxes]
        counts = {'all': {'falseCleared': 0, 'realFound': 0}, 'heldOut': {'falseCleared': 0, 'realFound': 0},
                  'classes': {cls: {'falseCleared': 0, 'realFound': 0} for cls in THRESHOLDS}}
        for case, keep in zip(cases, held):
            hit = any(c == case['cls'] and p >= THRESHOLDS[c] and iou(box, case['box']) >= IOU for c, p, box in found[case['image']])
            key = 'realFound' if case['label'] == 'real' else 'falseCleared'
            if hit == (case['label'] == 'real'):
                counts['all'][key] += 1
                counts['classes'][case['cls']][key] += 1
                if keep:
                    counts['heldOut'][key] += 1
        counts['sha256'] = hashlib.sha256(Path(weights).read_bytes()).hexdigest()
        result['models'][name] = counts
    return result


def history():
    """10/07·10/08(대머리·베이지 셔츠·남색 조끼)과 10/14(셔츠·폴로·남색 조끼) Claude 판별을 사례로 바꾼다."""
    from PIL import Image
    spec = importlib.util.spec_from_file_location('seed_fp_memory', ROOT / 'scripts' / 'seed-fp-memory.py')
    seed = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(seed)
    manifests = {}
    for folder, day in (('claude-webcam-fp-20261007', '20261007'), ('claude-webcam-fp-20261008', '20261008'),
                        ('claude-webcam-vest-fp-20261014', '20261014')):
        manifest = json.loads((DATASETS / folder / 'manifest.json').read_text(encoding='utf-8'))
        manifests[day] = (folder, {item['key']: item for item in manifest['items']})
    ids = dataset_ids()
    out = []
    for case in [*seed.cases(), *seed.cases_1014()]:
        day, rest = case['origin'].split('/', 1)
        day = day.removeprefix('claude-')
        key = rest.rsplit('#', 1)[0]
        folder, items = manifests[day]
        item = items.get(key)
        path = Path(case['path'])
        w, h = Image.open(path).size
        x1, y1, x2, y2 = case['xyxy']
        out.append({'origin': case['origin'], 'image': f'claude_{day}_{key}{path.suffix}', 'source_path': str(path),
                    'cls': case['cls'], 'label': case['label'], 'box': [x1 / w, y1 / h, x2 / w, y2 / h], 'date': day,
                    'datasetId': ids.get('local:' + folder) if item else None, 'datasetName': item['name'] if item else None,
                    'split': item['split'] if item else None})
    return out


def dataset_ids():
    sys.path.insert(0, str(ROOT / 'scripts'))
    import subprocess
    from dev import PG, environment
    rows = subprocess.check_output([str(PG / 'psql'), '-v', 'ON_ERROR_STOP=1', '-At', '-F', '\t', '-c',
                                    "SELECT url,id FROM external_datasets WHERE url LIKE 'local:%'"], env=environment(), text=True)
    return dict(line.split('\t') for line in rows.splitlines() if line)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('command', choices=['build', 'report'])
    parser.add_argument('--model', action='append', default=[], help='평가할 가중치(여러 번)')
    parser.add_argument('--train-dir', type=Path, help='학습 미사용을 가를 후보 스냅샷 images/train')
    parser.add_argument('--device', default='mps')
    args = parser.parse_args()
    if args.command == 'build':
        print('추가한 사례', append(history()), '· 전체', len(load()))
        return
    names = {path.name for path in args.train_dir.iterdir()} if args.train_dir else None
    print(json.dumps(evaluate({Path(m).parent.parent.name if Path(m).name in ('model.pt', 'best.pt') else Path(m).stem: Path(m)
                               for m in args.model}, args.device, names), ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
