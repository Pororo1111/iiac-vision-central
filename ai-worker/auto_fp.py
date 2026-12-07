"""자동 파이프라인 판별 작업(2026-10-21, V39·V40). scripts/dev.py가 `autofp`로 상시 실행한다.

1분마다 중앙에 판별 작업을 묻고(매일 정해진 시각, 기본 18:00 KST, 또는 관리자 '지금 실행'), 받으면:
  1) 지난 실행 이후의 오탐 의심 사진(장치 원본, 오버레이 없음)을 그때 장치에 적용된 모델로 다시 추론해 초안 박스를 만든다.
  2) 안전모·조끼 검출을 박스별로 판별한다. 기본(GEMMA)은 오탐 확인과 같은 fp-v5(기억 → 유사 사례 RAG → Gemma 재확인)이며,
     오탐 확인(observer)이 이미 판정한 박스는 그 판정을 그대로 쓴다. 설정이 CLAUDE면 번호 박스 판별 시트를 만들어
     Claude 헤드리스(claude -p, 읽기 도구만)에게 묻는다(사람·콘 초안 확인·사진 제외까지 한다).
  3) 정탐 박스와 사람·콘·장치 초안으로 날짜별 보강 데이터셋(.artifacts/ai-assets/datasets/auto-fp-YYYYMMDD)을 만들고,
     판별한 박스를 오탐 판단 기억(GEMMA·CLAUDE, pgvector)과 오탐 사례 평가(scripts/fp_eval.py)에 넣는다.
  4) 결과를 알리면 중앙이 데이터셋을 local:로 등록하고, 판별 사진이 기준 수 이상 쌓였으면 AUTO 학습을 만든다.
판별자는 판단만 한다. 파일 생성·DB 반영은 이 스크립트와 중앙이 한다. 작업 파일은 .artifacts/auto-fp/에 남는다.
"""
import concurrent.futures
import hashlib
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
import shutil
import subprocess
import sys
import time
import traceback
from urllib import error

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
sys.path.insert(0, str(ROOT / 'ai-worker'))
from ai_assets import BASE_MODEL, CLASSES  # noqa: E402
import fp_check  # noqa: E402
import fp_eval  # noqa: E402
import fp_memory  # noqa: E402
from fp_check import crop_region  # noqa: E402
from worker import api, ollama, training_busy  # noqa: E402

KST = timezone(timedelta(hours=9))
WORK = ROOT / '.artifacts' / 'auto-fp'
DATASETS = ROOT / '.artifacts' / 'ai-assets' / 'datasets'
RUNS = ROOT / '.artifacts' / 'training-runs'
# 판별 대상: IoT 화면에 보이는 조끼(0.2)와, 그보다 넉넉한 안전모 검출. 장치가 보낸 보호구 박스(0.4 이상)도 더한다.
PPE_MIN = {'safety_vest': 0.2, 'hard_hat': 0.3}
# 판별하지 않고 초안 그대로 라벨에 넣는 클래스. 틀린 초안이 보이면 Claude가 사진을 제외한다.
DRAFT_MIN = {'person': 0.25, 'traffic_cone': 0.4, 'signal_tower': 0.4, 'smart_cone': 0.4}
MAX_BOXES = 8
PHOTOS_PER_SHEET = 2
SHEETS_PER_CALL = 6
PARALLEL = 2
POLL = 60
KEEP_DAYS = 30
DEVICE = os.environ.get('TRAINING_DEVICE', 'mps')
CLAUDE = os.environ.get('CLAUDE_BIN') or shutil.which('claude') or str(Path.home() / '.local/bin/claude')
CLAUDE_MODEL = os.environ.get('AUTO_FP_CLAUDE_MODEL')
COLORS = {'safety_vest': (255, 128, 0), 'hard_hat': (190, 40, 220), 'person': (40, 110, 255)}
SHORT = {'safety_vest': 'vest', 'hard_hat': 'hat', 'person': 'P', 'traffic_cone': 'cone', 'signal_tower': 'tower', 'smart_cone': 'smart'}

PROMPT = """너는 공사·공항 현장 보호구(안전모 hard_hat, 안전조끼 safety_vest) 탐지 모델의 검출을 사진으로 확인하는 검토자다.
먼저 reference.jpg(이전 판별 예시: 초록 R=실제 보호구, 빨강 F=오탐)를 Read로 보고, 이번 시트 이미지를 모두 Read로 열어 판별하라.
시트 한 장에 사진이 최대 2장 위아래로 있다. 사진마다 머리글에 사진 키가 있고, 왼쪽은 전체 장면, 오른쪽은 번호별 확대다.
전체 장면의 번호 박스(주황=조끼 검출, 보라=안전모 검출)가 판별 대상이다. 파란 P1·P2… 박스는 사람 초안, 회색 C1·C2… 박스는 콘·장치 초안이다.

박스별 판정 v:
- R: 그 위치에 실제 보호구가 있다. 안전조끼는 반사띠·형광색 작업 조끼와 남색 인천공항(Incheon Airport) 조끼(반팔·긴팔 셔츠 위, 앞을 연 조끼 포함). 안전모는 실제 작업용 안전모.
- F: 오탐. 조끼 검출인데 일반 셔츠·와이셔츠·폴로·티셔츠·민소매·블레이저·정장·점퍼·패딩·앞치마이거나 사물(의자·가방·모니터 등). 안전모 검출인데 대머리·머리카락·일반 모자·후드·헤드폰·사물. 박스가 보호구가 아닌 곳(배경·다른 신체 부위)에 크게 어긋나 있어도 F.
- D: 너무 작거나 흐리거나 가려서 판단할 수 없음.
사진 제외 exclude=true: D가 하나라도 있거나, 사람이 착용한 안전조끼·안전모인데 번호 박스가 없거나(놓친 보호구. 선반·책상·의자에 놓인 착용하지 않은 보호구는 따지지 않는다), 실제 사람인데 P 박스가 없거나(화면 가장자리에 정수리·어깨 등 몸의 1/4 미만만 보이는 사람은 따지지 않는다), 한 P 박스가 여러 사람을 묶었거나, 실제 사람의 P 박스가 몸 범위와 크게 다른 경우. 제외한 사진도 R·F 판정은 그대로 적는다.
drop: 사람·콘·장치가 아닌 것을 잡은 초안 박스 번호 목록(예: 의자에 걸친 점퍼를 잡은 P2, 공기청정기를 잡은 C1). 라벨에서 빼므로 사진을 제외할 필요가 없다. 없으면 빈 목록.
seen: 그 박스 안에 실제로 보이는 것(예: "회색 반팔 와이셔츠", "남색 공항 조끼", "대머리") 20자 이내.

다른 파일은 열지 말고 판단 외의 작업은 하지 마라. 최종 답은 아래 형식의 JSON 한 개만 출력한다(설명·코드블록 금지).
{"photos":{"<사진 키>":{"boxes":{"1":{"v":"R","seen":"..."}},"drop":[],"exclude":false,"note":"제외·drop 이유(있을 때만, 40자 이내)"}}}
"""


def log(*values):
    print(datetime.now(KST).strftime('%m-%d %H:%M:%S'), *values, flush=True)


def iou(a, b):
    return fp_eval.iou(a, b)


def font(size):
    from PIL import ImageFont
    for path in ('/System/Library/Fonts/Supplemental/Arial Bold.ttf', '/System/Library/Fonts/Helvetica.ttc'):
        if Path(path).is_file():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default(size)


def model_path(model_id):
    if model_id:
        path = RUNS / model_id / 'release' / 'model.pt'
        if path.is_file():
            return path
    return BASE_MODEL


# ---- 1) 초안 ----
def prepare(job):
    """오탐 의심 사진마다 초안(사람·콘·장치)과 판별 대상 보호구 박스를 만든다."""
    from PIL import Image
    from ultralytics import YOLO
    model = YOLO(str(model_path(job.get('modelId'))))
    names = model.names
    photos, missing, empty = [], 0, 0
    for item in job['items']:
        source = Path(item['path'])
        if not source.is_file():
            missing += 1
            continue
        at = datetime.fromisoformat(item['capturedAt']).astimezone(KST)
        key = at.strftime('%m%d_%H%M%S_') + f'{at.microsecond // 1000:03d}_' + item['id'][:6]
        frame = Image.open(source).convert('RGB')
        w, h = frame.size
        result = model.predict(frame, conf=0.2, imgsz=640, device=DEVICE, verbose=False)[0]
        dets = []
        for b in result.boxes:
            x1, y1, x2, y2 = b.xyxy[0].tolist()
            dets.append({'cls': names[int(b.cls)], 'score': round(float(b.conf), 3),
                         'box': [round(x1 / w, 5), round(y1 / h, 5), round(x2 / w, 5), round(y2 / h, 5)], 'source': 'model'})
        candidates = [d for d in dets if d['cls'] in PPE_MIN and d['score'] >= PPE_MIN[d['cls']]]
        # 장치가 보낸 보호구 박스 중 다시 추론에서 겹치는 박스가 없는 것도 판별한다(장치의 오탐을 놓치지 않게).
        for obj in item.get('objects') or []:
            if obj['cls'] in PPE_MIN and not any(c['cls'] == obj['cls'] and iou(c['box'], obj['box']) >= 0.5 for c in candidates):
                candidates.append({'cls': obj['cls'], 'score': round(obj['score'], 3), 'box': [round(v, 5) for v in obj['box']], 'source': 'device'})
        candidates = sorted(candidates, key=lambda c: -c['score'])[:MAX_BOXES]
        if not candidates:
            empty += 1
            continue
        drafts = [d for d in dets if d['cls'] in DRAFT_MIN and d['score'] >= DRAFT_MIN[d['cls']]]
        # 초안 박스 번호: 사람 P1·P2…, 콘·장치 C1·C2…. Claude가 사람·콘이 아닌 것을 잡은 초안을 골라 뺄 수 있게 한다.
        for prefix, group in (('P', [d for d in drafts if d['cls'] == 'person']), ('C', [d for d in drafts if d['cls'] != 'person'])):
            for n, d in enumerate(group, 1):
                d['id'] = f'{prefix}{n}'
        photos.append({'key': key, 'id': item['id'], 'path': str(source), 'capturedAt': item['capturedAt'], 'deviceId': item['deviceId'],
                       'cameraId': item['cameraId'], 'size': [w, h], 'candidates': candidates, 'drafts': drafts,
                       'gemma': json.loads(item['gemmaVerdicts']) if item.get('gemmaVerdicts') else []})
    del model
    try:
        import torch
        if torch.backends.mps.is_available():
            torch.mps.empty_cache()
    except Exception:
        pass
    return photos, missing, empty


# ---- 2) 판별: Gemma(기본) ----
VERDICT = {'real': 'R', 'false': 'F', 'unsure': 'D'}


def gemma(body):
    """연결 실패는 판별 전체를 실패로 둔다(시작점을 옮기지 않아 다음 실행이 같은 사진을 다시 본다)."""
    try:
        return ollama('/api/chat', body)
    except error.HTTPError:
        raise
    except error.URLError as exc:
        if isinstance(exc.reason, TimeoutError):
            raise
        raise ConnectionError('Gemma(Ollama) 연결 실패: ' + type(exc.reason).__name__) from exc


def judge_gemma(photos):
    """박스별 fp-v5 판정. 오탐 확인(observer)이 같은 박스(같은 클래스, IoU 0.5 이상)를 이미 판정했으면 그대로 쓴다.
    판단 불가(unsure)가 있는 사진은 제외한다. Gemma는 사람·콘 초안 확인과 놓친 보호구 확인은 하지 않는다."""
    from collections import Counter
    from PIL import Image
    verdicts, methods, failures = {}, Counter(), []
    asked = reused = 0
    for p in photos:
        image = Image.open(p['path']).convert('RGB')
        boxes = {}
        for n, c in enumerate(p['candidates'], 1):
            hit = next((v for v in p['gemma'] if v.get('cls') == c['cls'] and v.get('box') and iou(v['box'], c['box']) >= 0.5), None)
            if hit:
                reused += 1
                verdict = hit
            else:
                try:
                    verdict = fp_check.judge(gemma, image, {'index': n, **c}, 1)
                    asked += 1
                except ConnectionError:
                    raise
                except Exception as exc:
                    failures.append(f'{type(exc).__name__}: {str(exc)[:80]}')
                    verdict = {'verdict': 'unsure', 'seen': '', 'method': 'error'}
            method = verdict.get('method') or 'gemma'
            methods[method] += 1
            boxes[n] = {'v': VERDICT[verdict['verdict']], 'seen': str(verdict.get('seen') or '')[:40], 'method': method}
        verdicts[p['key']] = {'boxes': boxes, 'drop': [], 'exclude': any(b['v'] == 'D' for b in boxes.values()), 'note': ''}
    return verdicts, {'gemmaCalls': asked, 'reused': reused, 'methods': dict(methods), 'failures': failures[:5]}


# ---- 2) 판별: Claude 헤드리스(설정 CLAUDE) ----
def panel(photo):
    from PIL import Image, ImageDraw
    big, small = font(30), font(18)
    frame = Image.open(photo['path']).convert('RGB')
    w, h = frame.size
    fw = 1000
    fh = round(h * fw / w)
    view = frame.resize((fw, fh))
    draw = ImageDraw.Draw(view)
    sx = lambda box: [box[0] * fw, box[1] * fh, box[2] * fw, box[3] * fh]  # noqa: E731
    for d in photo['drafts']:
        color = COLORS.get(d['cls'], (150, 150, 150))
        box = sx(d['box'])
        draw.rectangle(box, outline=color, width=2)
        draw.text((box[0] + 3, box[1] + 2), d['id'] + ('' if d['cls'] == 'person' else ' ' + SHORT[d['cls']]), fill=color, font=small)
    for n, c in enumerate(photo['candidates'], 1):
        box = sx(c['box'])
        draw.rectangle(box, outline=COLORS[c['cls']], width=4)
        tag = [box[0], max(0, box[1] - 34), box[0] + 34, max(34, box[1])]
        draw.rectangle(tag, fill=COLORS[c['cls']])
        draw.text((tag[0] + 8, tag[1] + 1), str(n), fill=(255, 255, 255), font=big)
    crops = []
    for n, c in enumerate(photo['candidates'], 1):
        region = crop_region(c['cls'], c['box'], w, h)
        crop = frame.crop(region).copy()
        cd = ImageDraw.Draw(crop)
        cd.rectangle([c['box'][0] * w - region[0], c['box'][1] * h - region[1], c['box'][2] * w - region[0], c['box'][3] * h - region[1]],
                     outline=COLORS[c['cls']], width=max(2, crop.width // 120))
        crop.thumbnail((240, 240))
        tile = Image.new('RGB', (250, 280), 'white')
        tile.paste(crop, ((250 - crop.width) // 2, 34 + (240 - crop.height) // 2))
        ImageDraw.Draw(tile).text((6, 4), f"#{n} {SHORT[c['cls']]} {c['score']:.2f}" + (' dev' if c['source'] == 'device' else ''),
                                  fill=COLORS[c['cls']], font=small)
        crops.append(tile)
    rows = (len(crops) + 1) // 2
    height = 44 + max(fh, rows * 284)
    out = Image.new('RGB', (fw + 20 + 500, height), (245, 245, 245))
    head = ImageDraw.Draw(out)
    at = datetime.fromisoformat(photo['capturedAt']).astimezone(KST)
    head.text((10, 8), f"{photo['key']}   {photo['deviceId']}/{photo['cameraId']}   {at:%Y-%m-%d %H:%M:%S}", fill=(0, 0, 0), font=font(24))
    out.paste(view, (0, 44))
    for i, tile in enumerate(crops):
        out.paste(tile, (fw + 20 + (i % 2) * 250, 44 + (i // 2) * 284))
    return out


def sheets(work, photos):
    from PIL import Image
    folder = work / 'sheets'
    folder.mkdir(parents=True, exist_ok=True)
    out = []
    for start in range(0, len(photos), PHOTOS_PER_SHEET):
        group = photos[start:start + PHOTOS_PER_SHEET]
        panels = [panel(p) for p in group]
        sheet = Image.new('RGB', (max(p.width for p in panels), sum(p.height for p in panels) + 16 * (len(panels) - 1)), (60, 60, 60))
        y = 0
        for p in panels:
            sheet.paste(p, (0, y))
            y += p.height + 16
        name = f'sheet_{len(out) + 1:04d}.jpg'
        sheet.save(folder / name, quality=85)
        out.append((name, group))
    return out


def reference(work):
    """이전 Claude 판별 사례(fp-eval)에서 정탐·오탐 확대 예시를 한 장으로 만든다. 처음 한 번 만들어 재사용한다."""
    from PIL import Image, ImageDraw
    target = fp_eval.FP_EVAL / 'reference.jpg'
    if not target.is_file():
        cases = fp_eval.load()
        picks = []
        for cls, label, count in (('safety_vest', 'real', 6), ('safety_vest', 'false', 6), ('hard_hat', 'false', 4)):
            group = sorted((c for c in cases if c['cls'] == cls and c['label'] == label),
                           key=lambda c: hashlib.sha256(c['origin'].encode()).hexdigest())
            picks += group[:count]
        tiles = []
        for c in picks:
            frame = Image.open(fp_eval.IMAGES / c['image']).convert('RGB')
            w, h = frame.size
            region = crop_region(c['cls'], c['box'], w, h)
            crop = frame.crop(region)
            crop.thumbnail((220, 220))
            tile = Image.new('RGB', (230, 262), 'white')
            tile.paste(crop, ((230 - crop.width) // 2, 36 + (220 - crop.height) // 2))
            color = (0, 150, 60) if c['label'] == 'real' else (220, 30, 30)
            ImageDraw.Draw(tile).text((6, 4), ('R ' if c['label'] == 'real' else 'F ') + SHORT[c['cls']], fill=color, font=font(24))
            tiles.append(tile)
        sheet = Image.new('RGB', (230 * 8, 262 * ((len(tiles) + 7) // 8)), 'white')
        for i, tile in enumerate(tiles):
            sheet.paste(tile, ((i % 8) * 230, (i // 8) * 262))
        sheet.save(target, quality=88)
    shutil.copy2(target, work / 'reference.jpg')


def ask(work, chunk, index):
    """시트 묶음 하나를 Claude에게 묻는다. (판정 dict, 비용) 또는 예외."""
    expected = {p['key']: list(range(1, len(p['candidates']) + 1)) for _, group in chunk for p in group}
    drafts = {p['key']: {d['id'] for d in p['drafts']} for _, group in chunk for p in group}
    prompt = (PROMPT + '\n이번 시트: ' + ', '.join('sheets/' + name for name, _ in chunk)
              + '\n사진 키와 판별할 번호: ' + json.dumps(expected, ensure_ascii=False))
    command = [CLAUDE, '-p', prompt, '--safe-mode', '--tools', 'Read', '--strict-mcp-config', '--permission-mode', 'dontAsk',
               '--output-format', 'json', '--no-session-persistence', '--max-turns', str(6 + 2 * len(chunk))]
    if CLAUDE_MODEL:
        command += ['--model', CLAUDE_MODEL]
    env = {k: os.environ[k] for k in ('HOME', 'USER', 'LOGNAME', 'LANG', 'TMPDIR', 'SHELL') if k in os.environ}
    env['PATH'] = str(Path(CLAUDE).parent) + ':/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin'
    done = subprocess.run(command, cwd=work, env=env, capture_output=True, text=True, timeout=1500)
    (work / 'judge').mkdir(exist_ok=True)
    (work / 'judge' / f'call_{index:03d}.json').write_text(done.stdout or done.stderr[-4000:], encoding='utf-8')
    if done.returncode:
        raise RuntimeError(f'claude 종료 코드 {done.returncode}: {done.stderr.strip()[-200:]}')
    out = json.loads(done.stdout)
    if out.get('is_error'):
        raise RuntimeError('claude 오류: ' + str(out.get('result'))[:200])
    text = out.get('result') or ''
    parsed = json.loads(text[text.index('{'):text.rindex('}') + 1])
    return check(parsed, expected, drafts), float(out.get('total_cost_usd') or 0)


def check(parsed, expected, drafts=None):
    """기대한 사진·번호에 맞는 판정만 남긴다. D가 있으면 사진을 제외한다."""
    valid = {}
    for key, numbers in expected.items():
        photo = (parsed.get('photos') or {}).get(key)
        if not isinstance(photo, dict) or not isinstance(photo.get('boxes'), dict):
            continue
        boxes = {}
        for n in numbers:
            box = photo['boxes'].get(str(n))
            if isinstance(box, str):
                box = {'v': box, 'seen': ''}
            if not isinstance(box, dict) or box.get('v') not in ('R', 'F', 'D'):
                boxes = None
                break
            boxes[n] = {'v': box['v'], 'seen': str(box.get('seen') or '')[:40]}
        if boxes is None:
            continue
        exclude = photo.get('exclude') is True or any(b['v'] == 'D' for b in boxes.values())
        drop = photo.get('drop') if isinstance(photo.get('drop'), list) else []
        known = (drafts or {}).get(key, set())
        if any(d not in known for d in drop):
            continue
        valid[key] = {'boxes': boxes, 'drop': sorted(set(drop)), 'exclude': exclude, 'note': str(photo.get('note') or '')[:80]}
    return valid


def judge(work, photos):
    """시트를 묶음으로 나눠 동시에 PARALLEL개씩 묻는다. 빠진 사진은 그 사진만 한 번 더 묻는다."""
    reference(work)
    pages = sheets(work, photos)
    chunks = [pages[i:i + SHEETS_PER_CALL] for i in range(0, len(pages), SHEETS_PER_CALL)]
    verdicts, cost, calls, failures = {}, 0.0, 0, []

    def attempt(chunk, index):
        try:
            return ask(work, chunk, index)
        except Exception as exc:
            failures.append(str(exc)[:200])
            return {}, 0.0

    with concurrent.futures.ThreadPoolExecutor(PARALLEL) as pool:
        for found, spent in pool.map(lambda pair: attempt(*pair), [(chunk, i + 1) for i, chunk in enumerate(chunks)]):
            verdicts.update(found)
            cost += spent
            calls += 1
    left = [(name, group) for name, group in pages if any(p['key'] not in verdicts for p in group)]
    for i in range(0, len(left), SHEETS_PER_CALL):
        found, spent = attempt(left[i:i + SHEETS_PER_CALL], len(chunks) + i // SHEETS_PER_CALL + 1)
        verdicts.update(found)
        cost += spent
        calls += 1
    return verdicts, {'claudeCalls': calls, 'costUsd': round(cost, 4), 'failures': failures[:5]}


def _dhash(path):
    from PIL import Image
    im = Image.open(path).convert('L').resize((9, 8))
    px = list(im.get_flattened_data()) if hasattr(im, 'get_flattened_data') else list(im.getdata())
    h = 0
    for r in range(8):
        for c in range(8):
            h = (h << 1) | (1 if px[r * 9 + c] > px[r * 9 + c + 1] else 0)
    return h


def deduplicate_photos(included, verdicts, threshold=5):
    """거의 동일한 웹캠 연속 프레임(dHash 해밍 거리 <= threshold)을 클러스터링해 대표 1장만 남긴다."""
    if len(included) <= 2:
        return included
    clusters = []
    for p in included:
        h = _dhash(p['path'])
        placed = False
        # 단색 테스트 이미지(h==0)나 같은 파일 경로는 중복 압축에서 제외한다.
        if h not in (0, (1 << 64) - 1):
            for cl in clusters:
                if cl[0][1] == p['path']:
                    continue
                if (h ^ cl[0][0]).bit_count() <= threshold:
                    cl.append((h, p['path'], p))
                    placed = True
                    break
        if not placed:
            clusters.append([(h, p['path'], p)])
    if len(clusters) < 2:
        return included
    out = []
    for cl in clusters:
        def score(entry):
            p = entry[2]
            judged = verdicts[p['key']]['boxes']
            reals = sum(1 for b in judged.values() if b['v'] == 'R')
            return (reals, len({d['cls'] for d in p['drafts']}), len(p['drafts']))
        out.append(max(cl, key=score)[2])
    return out


# ---- 3) 데이터셋·기억·사례 ----
def build_dataset(day, photos, verdicts, judge_name='GEMMA'):
    """판별해 제외하지 않은 사진으로 6클래스 데이터셋을 만든다. 같은 분(MMDD_HHMM) 프레임은 한쪽 split에만 둔다."""
    from yolo_datasets import validate_dataset
    included = [p for p in photos if p['key'] in verdicts and not verdicts[p['key']]['exclude']]
    included = deduplicate_photos(included, verdicts)
    if len(included) < 2:
        return None, {}, '데이터셋에 넣을 사진이 2장 미만'
    name = f'auto-fp-{day}'
    n = 2
    while (DATASETS / name).exists():
        name = f'auto-fp-{day}-{n}'
        n += 1
    out = DATASETS / name
    digest = lambda g: hashlib.sha256((name + g).encode()).hexdigest()  # noqa: E731
    groups = sorted({p['key'][:9] for p in included}, key=digest)
    val = {g for g in groups if int(digest(g)[:8], 16) % 8 == 0}
    if len(val) == len(groups):
        val = set()  # 묶음이 모두 val로 가면 train이 비므로 아래 규칙(마지막 사진만 val)을 쓴다
    if not val and len(groups) >= 2:
        val = {groups[0]}
    placed, items, boxes = {}, [], {c: 0 for c in CLASSES}
    for i, p in enumerate(included):
        # 묶음이 하나뿐이면 마지막 사진을 val로 둔다(학습에는 train·val이 모두 필요하다).
        split = 'val' if p['key'][:9] in val or (not val and i == len(included) - 1) else 'train'
        image = f"auto_fp_{p['key']}.jpg"
        lines = []
        judged = verdicts[p['key']]['boxes']
        dropped = set(verdicts[p['key']].get('drop', []))
        for d in [d for d in p['drafts'] if d['id'] not in dropped] + [c for k, c in enumerate(p['candidates'], 1) if judged[k]['v'] == 'R']:
            x1, y1, x2, y2 = (max(0.0, min(1.0, v)) for v in d['box'])
            if x2 <= x1 or y2 <= y1:
                continue
            lines.append(f"{CLASSES.index(d['cls'])} {(x1 + x2) / 2:.6f} {(y1 + y2) / 2:.6f} {x2 - x1:.6f} {y2 - y1:.6f}")
            boxes[d['cls']] += 1
        for sub in ('images', 'labels'):
            (out / sub / split).mkdir(parents=True, exist_ok=True)
        shutil.copy2(p['path'], out / 'images' / split / image)
        (out / 'labels' / split / (image[:-4] + '.txt')).write_text('\n'.join(lines) + ('\n' if lines else ''), encoding='utf-8')
        placed[p['key']] = (split, image)
        items.append({'key': p['key'], 'fpCheckId': p['id'], 'split': split, 'name': image, 'dropped': sorted(dropped),
                      'falseBoxes': sum(1 for b in judged.values() if b['v'] == 'F'), 'realBoxes': sum(1 for b in judged.values() if b['v'] == 'R')})
    counts = {'train': sum(1 for i in items if i['split'] == 'train'), 'val': sum(1 for i in items if i['split'] == 'val'), 'test': 0,
              'boxes': sum(boxes.values())}
    (out / 'data.yaml').write_text(f"path: {out}\ntrain: images/train\nval: images/val\nnc: {len(CLASSES)}\nnames: {CLASSES}\n", encoding='utf-8')
    (out / 'manifest.json').write_text(json.dumps({
        'policy': 'auto-fp-v2', 'humanReviewed': False, 'reviewedBy': judge_name,
        'source': '자동 파이프라인: 오탐 의심 사진(fp_checks, 장치 원본 프레임)', 'rule': PROMPT.split('\n\n')[1] if judge_name.startswith('Claude') else '박스별 fp-v5 판정(ai-worker/fp_check.py). 판단 불가 박스가 있는 사진은 제외. 사람·콘 초안은 확인하지 않음',
        'draft': {'ppeMin': PPE_MIN, 'draftMin': DRAFT_MIN}, 'counts': counts, 'boxes': boxes, 'items': items},
        ensure_ascii=False, indent=1), encoding='utf-8')
    try:
        validate_dataset(out / 'data.yaml')
    except Exception as exc:
        shutil.rmtree(out)
        return None, {}, f'데이터셋 검증 실패: {exc}'[:200]
    return {'name': name, 'yamlPath': str(out / 'data.yaml'), 'classes': CLASSES, 'counts': json.dumps(counts)}, placed, None


def remember(photos, verdicts, judge):
    """판별한 R·F 박스를 오탐 판단 기억(출처 GEMMA·CLAUDE)에 넣는다. 같은 origin은 갱신만 한다.
    Gemma가 기억 사례만으로 결정한 박스(method memory)는 기존 사례의 복사라 넣지 않는다."""
    from PIL import Image
    added = 0
    for p in photos:
        verdict = verdicts.get(p['key'])
        if not verdict:
            continue
        frame = Image.open(p['path']).convert('RGB')
        w, h = frame.size
        for n, c in enumerate(p['candidates'], 1):
            judged = verdict['boxes'][n]
            if judged['v'] not in ('R', 'F') or judged.get('method') == 'memory':
                continue
            crop = frame.crop(crop_region(c['cls'], c['box'], w, h))
            label = 'real' if judged['v'] == 'R' else 'false'
            note = (f'{judge.title()} 자동 판별 ' + ('정탐' if label == 'real' else '오탐') + (': ' + judged['seen'] if judged['seen'] else ''))[:200]
            api('/fp-memory/seed', {'origin': f"auto-{judge.lower()}/{p['id']}#{n}", 'cls': c['cls'], 'label': label, 'box': c['box'],
                                    'note': note, 'vector': fp_memory.embed(crop), 'model': fp_memory.NAME, 'crop': fp_memory.jpeg(crop),
                                    'source': judge})
            added += 1
    return added


def eval_cases(photos, verdicts, placed, external_id, judge):
    cases = []
    for p in photos:
        verdict = verdicts.get(p['key'])
        if not verdict:
            continue
        split, image = placed.get(p['key'], (None, f"auto_fp_{p['key']}.jpg"))
        for n, c in enumerate(p['candidates'], 1):
            if verdict['boxes'][n]['v'] not in ('R', 'F'):
                continue
            cases.append({'origin': f"auto-{judge.lower()}/{p['id']}#{n}", 'judge': judge.lower(), 'image': image, 'source_path': p['path'], 'cls': c['cls'],
                          'label': 'real' if verdict['boxes'][n]['v'] == 'R' else 'false', 'box': c['box'],
                          'date': datetime.fromisoformat(p['capturedAt']).astimezone(KST).strftime('%Y%m%d'),
                          'datasetId': external_id if split else None, 'datasetName': image if split else None, 'split': split})
    return cases


# ---- 실행 ----
def run(job, work):
    if not job['items']:
        return {'status': 'SKIPPED', 'photos': 0, 'judged': 0, 'excluded': 0, 'falseBoxes': 0, 'realBoxes': 0, 'memoryAdded': 0,
                'message': '판별할 오탐 의심 사진이 없습니다.'}, None
    judge_name = job.get('judge') or 'GEMMA'
    if judge_name == 'CLAUDE' and not Path(CLAUDE).is_file():
        raise RuntimeError('claude CLI를 찾지 못했습니다(CLAUDE_BIN).')
    work.mkdir(parents=True, exist_ok=True)
    log('판별 시작', job['runId'][:8], '판별자', judge_name, '사진', len(job['items']), '모델', job.get('modelId'))
    photos, missing, empty = prepare(job)
    (work / 'photos.json').write_text(json.dumps(photos, ensure_ascii=False, indent=1), encoding='utf-8')
    if not photos:
        verdicts, detail = {}, {}
    elif judge_name == 'CLAUDE':
        verdicts, detail = judge(work, photos)
    else:
        verdicts, detail = judge_gemma(photos)
    detail['judge'] = judge_name
    (work / 'verdicts.json').write_text(json.dumps(verdicts, ensure_ascii=False, indent=1), encoding='utf-8')
    if photos and not verdicts:
        raise RuntimeError('판별 결과가 없습니다: ' + '; '.join(detail.get('failures') or [])[:300])
    day = datetime.now(KST).strftime('%Y%m%d')
    dataset, placed, reason = build_dataset(day, photos, verdicts,
                                            'Gemma fp-v5(기억·유사 사례·재확인)' if judge_name == 'GEMMA' else 'Claude 헤드리스(claude -p, 사진 직접 확인)')
    memory = remember(photos, verdicts, judge_name)
    judged = [p for p in photos if p['key'] in verdicts]
    flat = [b['v'] for p in judged for b in verdicts[p['key']]['boxes'].values()]
    detail.update({'missing': missing, 'noCandidates': empty, 'unjudged': len(photos) - len(judged), 'work': work.name,
                   'dataset': dataset['name'] if dataset else None, 'datasetSkipped': reason})
    status = {'status': 'DONE', 'photos': len(job['items']), 'judged': len(placed), 'excluded': len(judged) - len(placed),
              'falseBoxes': flat.count('F'), 'realBoxes': flat.count('R'), 'memoryAdded': memory, 'detail': json.dumps(detail, ensure_ascii=False),
              'dataset': dataset,
              'verdicts': [{'fpCheckId': p['id'], 'verdicts': json.dumps({
                  'judge': judge_name.lower(),
                  'boxes': [{'n': n, 'cls': c['cls'], 'score': c['score'], 'box': c['box'], 'source': c['source'],
                             'method': verdicts[p['key']]['boxes'][n].get('method', judge_name.lower()),
                             'label': {'R': 'real', 'F': 'false', 'D': 'unsure'}[verdicts[p['key']]['boxes'][n]['v']],
                             'seen': verdicts[p['key']]['boxes'][n]['seen']} for n, c in enumerate(p['candidates'], 1)],
                  'excluded': verdicts[p['key']]['exclude'], 'drop': verdicts[p['key']].get('drop', []), 'note': verdicts[p['key']]['note'],
                  'dataset': dataset['name'] if dataset and p['key'] in placed else None,
                  'split': placed.get(p['key'], (None,))[0]}, ensure_ascii=False)} for p in judged]}
    status['message'] = (f"사진 {len(job['items'])}장 중 {len(judged)}장 {judge_name.title()} 판별(오탐 박스 {flat.count('F')}·정탐 {flat.count('R')}), "
                         f"데이터셋 {len(placed)}장, 기억 {memory}건")
    return status, (photos, verdicts, placed, judge_name)


def process(job):
    started = datetime.now(KST)
    work = WORK / f"{started:%Y%m%d-%H%M}-{job['runId'][:8]}"
    keep = None
    try:
        payload, keep = run(job, work)
    except Exception as exc:
        traceback.print_exc()
        payload = {'status': 'FAILED', 'message': f'판별 작업 실패: {exc}'[:500]}
    path = f"/auto-pipeline/runs/{job['runId']}/finish"
    try:
        finished = api(path, payload)
    except error.HTTPError as exc:
        # 등록 거절(경로·중복 등)이면 실패로라도 끝을 알려 다음 실행을 막지 않는다.
        reason = exc.read().decode(errors='replace')[:200]
        log('결과 등록 거절', exc.code, reason)
        finished = api(path, {'status': 'FAILED', 'message': f'결과 등록 거절({exc.code}): {reason}'[:500]})
        keep = None
    log('판별 끝', job['runId'][:8], payload['status'], payload.get('message'))
    if keep and finished:
        photos, verdicts, placed, judge_name = keep
        added = fp_eval.append(eval_cases(photos, verdicts, placed, finished.get('externalId'), judge_name))
        log('오탐 사례 평가에 추가', added)


def prune():
    if not WORK.is_dir():
        return
    limit = time.time() - KEEP_DAYS * 86400
    for folder in WORK.iterdir():
        if folder.is_dir() and folder.stat().st_mtime < limit:
            shutil.rmtree(folder, ignore_errors=True)


def main():
    log('자동 파이프라인 판별 작업 대기 시작', '(Claude 판별 시 claude:', CLAUDE + ')')
    while True:
        if training_busy():
            time.sleep(POLL)
            continue
        try:
            job = api('/auto-pipeline/claim', {})
        except Exception as exc:
            log('작업 확인 실패', exc)
            time.sleep(POLL)
            continue
        if not job:
            time.sleep(POLL)
            continue
        process(job)
        prune()


if __name__ == '__main__':
    main()
