"""2c 다섯 장면(seq/v2c_1~4 클립, stills/v2c_5.jpg)을 후보 모델로 프레임마다 추론해 감지 박스를 만든다.

- 사람은 프레임 사이에서 IoU로 이어 붙이고(잠깐 놓쳐도 12프레임까지 유지), 위치를 부드럽게 한다.
- 라바콘 박스 아래 중심점을 이은 볼록 다각형을 작업 구역으로 본다.
- 안전모가 머리 쪽에 잡힌 사람은 작업자. 안전모 없이 작업 구역 안에 발이 있는 사람은
  경보 장면(1, 2)에서 빨간 경보 박스가 된다. 2는 안전모가 안 잡히는 작업자가 있어, 구역 안에서 움직이는 사람만 경보로 본다. 경보 이름표 문구('안전모 미착용', '구역 침범')는 연출이다.

사용: .venv\\Scripts\\python 혁신데이\\tools\\v2c_boxes.py
결과: 혁신데이/video/src/v2cBoxes.json
"""
import json
from pathlib import Path

import numpy as np
from ultralytics import YOLO

import imio

ROOT = Path(__file__).resolve().parent.parent
REPO = ROOT.parent
PUB = ROOT / 'video' / 'public'
MODEL = REPO / '.artifacts' / 'downloads' / 'model-b7bbf8a0-20261207' / 'model-b7bbf8a0-20261207.pt'
OUT = ROOT / 'video' / 'src' / 'v2cBoxes.json'

GREEN, AMBER, RED = '#2fd67b', '#ffb020', '#ff4b4b'
# 장면 번호: (프레임 목록, 경보 이름표 또는 None)
SCENES = {
    1: (sorted((PUB / 'seq' / 'v2c_1').glob('*.jpg')), '안전모 미착용'),
    2: (sorted((PUB / 'seq' / 'v2c_2').glob('*.jpg')), '구역 침범'),
    3: (sorted((PUB / 'seq' / 'v2c_3').glob('*.jpg')), None),
    4: (sorted((PUB / 'seq' / 'v2c_4').glob('*.jpg')), None),
    5: ([PUB / 'stills' / 'v2c_5.jpg'], None),
}
CONF, IMGSZ = 0.2, 1280
MIN_H = 0.1  # 이보다 작은(먼) 사람은 표시하지 않는다
HOLD, EMA = 12, 0.55
MIN_CONF = 0.6  # 평균 신뢰도가 이보다 낮은 사람은 표시하지 않는다
CACHE = ROOT / 'gen' / 'v2c_dets.json'


def iou(a, b):
    x1, y1 = max(a[0], b[0]), max(a[1], b[1])
    x2, y2 = min(a[2], b[2]), min(a[3], b[3])
    inter = max(0, x2 - x1) * max(0, y2 - y1)
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union else 0


def hull(points):
    pts = sorted(set(points))
    if len(pts) < 3:
        return pts

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower, upper = [], []
    for p in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    for p in reversed(pts):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return lower[:-1] + upper[:-1]


def inside(poly, p):
    hit = False
    for i in range(len(poly)):
        (x1, y1), (x2, y2) = poly[i], poly[i - 1]
        if (y1 > p[1]) != (y2 > p[1]) and p[0] < (x2 - x1) * (p[1] - y1) / (y2 - y1) + x1:
            hit = not hit
    return hit


def detect(model, frames):
    dets = []
    for path in frames:
        img = imio.read(path)
        h, w = img.shape[:2]
        res = model.predict(img, conf=CONF, imgsz=IMGSZ, verbose=False)[0]
        items = []
        for b in res.boxes:
            x1, y1, x2, y2 = b.xyxy[0].tolist()
            items.append((model.names[int(b.cls)], float(b.conf), (x1 / w, y1 / h, x2 / w, y2 / h)))
        dets.append(items)
    return dets


def work_zone(dets):
    # 라바콘은 움직이지 않으니 모든 프레임의 라바콘을 위치별로 묶어 중앙값을 쓴다
    groups = []
    for items in dets:
        for cls, conf, box in items:
            if cls not in ('traffic_cone', 'smart_cone') or conf < 0.5:
                continue
            for g in groups:
                if iou(g[-1], box) > 0.3:
                    g.append(box)
                    break
            else:
                groups.append([box])
    keep = [np.median(np.array(g), axis=0) for g in groups if len(g) >= max(1, len(dets) // 3)]
    pts = [((b[0] + b[2]) / 2, b[3]) for b in keep]
    poly = hull(pts)
    if len(poly) < 3:
        return poly
    cx, cy = np.mean(poly, axis=0)
    return [(cx + (x - cx) * 1.08, cy + (y - cy) * 1.08) for x, y in poly]


def track_people(dets):
    tracks = []  # {'box', 'miss', 'hits', 'confs', 'f': {frame: (box, helmet, helmet_box)}}
    for fi, items in enumerate(dets):
        people = [(c, b) for cls, c, b in items if cls == 'person']
        hats = [(c, b) for cls, c, b in items if cls == 'hard_hat']
        used = set()
        for t in sorted(tracks, key=lambda t: -t['hits']):
            if t['miss'] > HOLD:
                continue
            best, bi = 0.3, None
            for i, (_, b) in enumerate(people):
                if i not in used and iou(t['box'], b) > best:
                    best, bi = iou(t['box'], b), i
            if bi is None:
                t['miss'] += 1
                continue
            used.add(bi)
            c, b = people[bi]
            t['box'] = tuple(EMA * nb + (1 - EMA) * ob for nb, ob in zip(b, t['box']))
            t['miss'], t['hits'] = 0, t['hits'] + 1
            t['confs'].append(c)
        for i, (c, b) in enumerate(people):
            if i not in used:
                tracks.append({'box': b, 'miss': 0, 'hits': 1, 'confs': [c], 'f': {}, 'start': fi})
        for t in tracks:
            if t['miss'] > HOLD:
                continue
            x1, y1, x2, y2 = t['box']
            head = (x1 - 0.01, y1 - 0.03, x2 + 0.01, y1 + (y2 - y1) * 0.5)
            hat = next(
                (hb for hc, hb in hats if head[0] <= (hb[0] + hb[2]) / 2 <= head[2] and head[1] <= (hb[1] + hb[3]) / 2 <= head[3]),
                None,
            )
            t['f'][fi] = (t['box'], hat)
    return tracks


def smooth(flags, k=5):
    out = []
    for i in range(len(flags)):
        win = flags[max(0, i - k // 2): i + k // 2 + 1]
        out.append(sum(win) * 2 > len(win))
    return out


def fill(track, n, tail, gap=10**6):
    # 사람이 겹쳐 잠깐 놓친 구간은 앞 박스로 채우고, 끝 무렵에 놓치면 마지막 박스로 끝까지 유지한다
    seen = [i for i, e in enumerate(track) if e]
    if not seen:
        return track
    out = list(track)
    for a, b in zip(seen, seen[1:]):
        if b - a - 1 <= gap:
            for i in range(a + 1, b):
                out[i] = track[a]
    if n - 1 - seen[-1] <= tail:
        for i in range(seen[-1] + 1, n):
            out[i] = track[seen[-1]]
    return out


def build(scene, n, alert, dets):
    zone = work_zone(dets)
    tracks = track_people(dets)
    min_hits = 1 if n == 1 else max(8, int(n * 0.4))
    result = []
    for t in tracks:
        if t['hits'] < min_hits:
            continue
        span = sorted(t['f'])
        boxes = [t['f'][i][0] for i in span]
        if np.median([b[3] - b[1] for b in boxes]) < (0.2 if scene == 4 else MIN_H):
            continue
        helmet = sum(1 for i in span if t['f'][i][1]) / len(span)
        conf = round(float(np.mean(t['confs'])), 2)
        if conf < MIN_CONF:
            continue
        in_zone = smooth([bool(zone) and inside(zone, ((b[0] + b[2]) / 2, b[3])) for b in boxes])
        # 2(구역 침범): 안전모가 안 잡혀도 구역 안에서 제자리에 있는 사람은 작업자, 움직이는 사람은 침범으로 본다
        cxs = [(b[0] + b[2]) / 2 for b in boxes]
        moving = max(cxs) - min(cxs) > 0.04
        worker = helmet > 0.3 or (alert is None and any(in_zone)) or (scene == 2 and any(in_zone) and not moving)
        person, hats = [None] * n, [None] * n
        for i, fi in enumerate(span):
            b = boxes[i]
            xywh = [round(b[0], 4), round(b[1], 4), round(b[2] - b[0], 4), round(b[3] - b[1], 4)]
            if worker:
                high = scene == 3 and b[3] < 0.5
                person[fi] = xywh + [f"{'고소 작업자' if high else '작업자'} {conf:.2f}", GREEN, 0]
                hb = t['f'][fi][1]
                if hb:
                    hats[fi] = [round(hb[0], 4), round(hb[1], 4), round(hb[2] - hb[0], 4), round(hb[3] - hb[1], 4), '안전모', GREEN, 0]
            elif alert and in_zone[i]:
                person[fi] = xywh + [alert, RED, 1]
            else:
                person[fi] = xywh + [f'여객 {conf:.2f}', AMBER, 0]
        result.append(fill(person, n, tail=30))
        if any(hats):
            result.append(fill(hats, n, tail=0, gap=10))
    print(f'장면 {scene}: 프레임 {n}, 구역 꼭짓점 {len(zone)}, 표시 {len(result)}개')
    for track in result:
        labels = sorted({e[4] for e in track if e})
        print('   ', labels, f'{sum(1 for e in track if e)}프레임')
    return {'n': n, 'zone': [[round(x, 4), round(y, 4)] for x, y in zone], 'tracks': result}


def main() -> None:
    cache = json.loads(CACHE.read_text(encoding='utf-8')) if CACHE.exists() else {}
    model = YOLO(str(MODEL)) if len(cache) < len(SCENES) else None
    data = {}
    for s, (frames, alert) in SCENES.items():
        if str(s) not in cache:
            cache[str(s)] = detect(model, frames)
            CACHE.write_text(json.dumps(cache), encoding='utf-8')
        data[str(s)] = build(s, len(frames), alert, cache[str(s)])
    OUT.write_text(json.dumps(data, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    print(f'저장: {OUT}')


if __name__ == '__main__':
    main()
