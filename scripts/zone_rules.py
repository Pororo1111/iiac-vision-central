"""작업자 판정과 다각형 영역 침입 판정 규칙(참고 구현).

IoT 워커가 같은 규칙을 돌리도록 만든 기준 코드다. 표준 라이브러리만 쓰므로 그대로 복사해 쓸 수 있다.
좌표는 픽셀이든 0~1 정규화든 한 프레임 안에서 같은 단위면 된다. 박스는 [x1, y1, x2, y2].

1. 작업자: 사람 박스에 안전모(`hard_hat`) 또는 안전조끼(`safety_vest`)가 연결되면 작업자다.
   연결 위치는 중앙 `DetectionService.owner()`(`ppe-assoc-v1`)와 같다. 셔츠를 조끼로 잡는 약한 오탐이
   작업자 판정(=침입 제외)으로 이어지지 않도록 표시 기준보다 높은 신뢰도만 쓰고, 추적 ID별로
   최근 `window_seconds` 동안 여러 번 연결되어야 작업자가 된다. 한 번 작업자가 되면 보호구가 잠깐
   안 보여도 `hold_seconds` 동안 유지한다. 추적 ID가 없는 사람은 그 프레임 연결만 본다.
2. 침입: 작업자가 아닌 사람의 박스가 다각형 영역과 겹치고, 겹친 면적이 박스 면적의 `min_overlap`
   이상이면 그 영역 침입이다(발 위치 기준점은 쓰지 않는다). 다각형은 오목해도 된다.
   영역은 라바콘 바닥점 다각형 원래 크기를 쓴다(ZONE_EXPAND 확장 미적용). 시작은 침입 프레임 2개 연속,
   종료는 침입 아님이 2초 지속될 때다(IoT `app/collection.py` transition에서 적용, 2026-10-17 합의).
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class ZoneConfig:
    hat_conf: float = 0.8           # 작업자 판정에 쓰는 안전모 최소 신뢰도
    vest_conf: float = 0.4          # 작업자 판정에 쓰는 조끼 최소 신뢰도(화면 검출 기준이 더 높으면 그 값)
    window_seconds: float = 2.0     # 연결 횟수를 세는 최근 구간
    min_links: int = 2              # 구간 안 최소 연결 프레임 수
    min_fraction: float = 0.3       # 구간 안 관측 중 연결 비율
    hold_seconds: float = 3.0       # 작업자 판정 유지 시간
    forget_seconds: float = 10.0    # 이보다 오래 안 보인 추적 ID 기록 삭제
    min_overlap: float = 0.02       # 겹친 면적 / 사람 박스 면적


def owner(persons: list[dict], gear: list[float], hat: bool) -> int:
    """보호구 박스를 연결할 사람의 목록 위치. 후보가 없으면 -1. 중앙 owner()와 같은 규칙."""
    gx, gy, gh = (gear[0] + gear[2]) / 2, (gear[1] + gear[3]) / 2, gear[3] - gear[1]
    best, best_distance = -1, float('inf')
    for i, p in enumerate(persons):
        x1, y1, x2, y2 = p['box']
        h = y2 - y1
        if h <= 0 or gx < x1 or gx > x2:
            continue
        top, bottom = (y1 - 0.10 * h, y1 + 0.35 * h) if hat else (y1 + 0.15 * h, y1 + 0.85 * h)
        if gy < top or gy > bottom:
            continue
        if hat and gh > 0.5 * h:
            continue
        anchor = y1 + 0.12 * h if hat else y1 + 0.45 * h
        distance = (((gx - (x1 + x2) / 2) ** 2 + (gy - anchor) ** 2) ** 0.5) / h
        if distance < best_distance:
            best, best_distance = i, distance
    return best


def linked(objects: list[dict], cfg: ZoneConfig) -> tuple[list[dict], set[int]]:
    """프레임 객체 목록 → (사람 목록, 신뢰도 기준을 넘는 보호구가 연결된 사람 위치 집합)."""
    persons = [o for o in objects if o['cls'] == 'person']
    result = set()
    for o in objects:
        hat = o['cls'] == 'hard_hat'
        if not hat and o['cls'] != 'safety_vest':
            continue
        if o.get('conf', 1.0) < (cfg.hat_conf if hat else cfg.vest_conf):
            continue
        i = owner(persons, o['box'], hat)
        if i >= 0:
            result.add(i)
    return persons, result


@dataclass
class _Track:
    seen: list = field(default_factory=list)   # [(시각, 연결 여부)]
    worker_until: float = float('-inf')
    last_seen: float = 0.0


class WorkerTracker:
    """카메라 하나당 하나. update()가 사람마다 작업자 여부를 붙인 목록을 돌려준다."""

    def __init__(self, cfg: ZoneConfig | None = None):
        self.cfg = cfg or ZoneConfig()
        self.tracks: dict[object, _Track] = {}

    def update(self, t: float, objects: list[dict]) -> list[dict]:
        cfg = self.cfg
        persons, links = linked(objects, cfg)
        out = []
        for i, p in enumerate(persons):
            tid, now_linked = p.get('id'), i in links
            if tid is None:
                out.append({**p, 'worker': now_linked})
                continue
            tr = self.tracks.setdefault(tid, _Track())
            tr.last_seen = t
            tr.seen.append((t, now_linked))
            tr.seen = [s for s in tr.seen if s[0] > t - cfg.window_seconds]
            hits = sum(1 for _, ok in tr.seen if ok)
            if hits >= cfg.min_links and hits >= cfg.min_fraction * len(tr.seen):
                tr.worker_until = t + cfg.hold_seconds
            out.append({**p, 'worker': t <= tr.worker_until})
        for tid in [k for k, tr in self.tracks.items() if tr.last_seen < t - cfg.forget_seconds]:
            del self.tracks[tid]
        return out


def _clip(poly: list, edge: str, value: float) -> list:
    """Sutherland–Hodgman: 다각형을 축 정렬 반평면 하나로 자른다."""
    def inside(p):
        return {'l': p[0] >= value, 'r': p[0] <= value, 't': p[1] >= value, 'b': p[1] <= value}[edge]

    def cross(a, b):
        if edge in 'lr':
            k = (value - a[0]) / (b[0] - a[0])
            return (value, a[1] + k * (b[1] - a[1]))
        k = (value - a[1]) / (b[1] - a[1])
        return (a[0] + k * (b[0] - a[0]), value)

    out = []
    for i, cur in enumerate(poly):
        prev = poly[i - 1]
        if inside(cur):
            if not inside(prev):
                out.append(cross(prev, cur))
            out.append(cur)
        elif inside(prev):
            out.append(cross(prev, cur))
    return out


def _area(poly: list) -> float:
    return abs(sum(poly[i - 1][0] * p[1] - p[0] * poly[i - 1][1] for i, p in enumerate(poly))) / 2


def overlap(box: list[float], polygon: list) -> float:
    """사람 박스 면적 중 다각형과 겹친 비율(0~1). 다각형이 오목해도 면적은 정확하다."""
    x1, y1, x2, y2 = box
    box_area = (x2 - x1) * (y2 - y1)
    if box_area <= 0 or len(polygon) < 3:
        return 0.0
    poly = [tuple(p) for p in polygon]
    for edge, value in (('l', x1), ('r', x2), ('t', y1), ('b', y2)):
        poly = _clip(poly, edge, value)
        if not poly:
            return 0.0
    return min(1.0, _area(poly) / box_area)


def intruders(persons: list[dict], zones: dict, cfg: ZoneConfig | None = None) -> dict:
    """WorkerTracker.update() 결과와 {영역 ID: 다각형} → {영역 ID: 침입한 사람 목록}. 작업자는 제외."""
    cfg = cfg or ZoneConfig()
    return {zone_id: [p for p in persons if not p.get('worker') and overlap(p['box'], poly) >= cfg.min_overlap]
            for zone_id, poly in zones.items()}
