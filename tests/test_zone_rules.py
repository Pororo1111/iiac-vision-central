"""작업자·영역 침입 규칙(scripts/zone_rules.py)을 합성 박스로 검사한다. 모델 없이 실행된다."""
import sys
from pathlib import Path
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from zone_rules import WorkerTracker, ZoneConfig, intruders, overlap

SQUARE = [(100, 100), (300, 100), (300, 300), (100, 300)]
# ㄷ자 오목 다각형: 가운데(150~250, 100~250)가 비어 있다
U_SHAPE = [(100, 100), (150, 100), (150, 250), (250, 250), (250, 100), (300, 100), (300, 300), (100, 300)]


def person(x, y, tid=1, w=40, h=120):
    return {'cls': 'person', 'id': tid, 'box': [x, y, x + w, y + h], 'conf': 0.9}


def vest(p, conf=0.9):
    x1, y1, x2, y2 = p['box']
    h = y2 - y1
    return {'cls': 'safety_vest', 'box': [x1 + 5, y1 + 0.3 * h, x2 - 5, y1 + 0.6 * h], 'conf': conf}


def hat(p, conf=0.9):
    x1, y1, x2, y2 = p['box']
    return {'cls': 'hard_hat', 'box': [x1 + 10, y1 - 5, x2 - 10, y1 + 15], 'conf': conf}


class OverlapTest(unittest.TestCase):
    def test_inside_outside_partial(self):
        self.assertAlmostEqual(overlap([150, 150, 200, 200], SQUARE), 1.0)
        self.assertEqual(overlap([0, 0, 50, 50], SQUARE), 0.0)
        self.assertAlmostEqual(overlap([250, 150, 350, 250], SQUARE), 0.5)

    def test_edge_touch_is_zero(self):
        self.assertEqual(overlap([300, 150, 340, 270], SQUARE), 0.0)

    def test_concave_hole(self):
        self.assertEqual(overlap([170, 120, 230, 240], U_SHAPE), 0.0)
        self.assertAlmostEqual(overlap([120, 120, 180, 180], U_SHAPE), 0.5)

    def test_upper_body_overlap_counts(self):
        # 발은 영역 밖(아래)이고 상체만 영역에 걸친 사람도 침입으로 본다
        p = person(280, 220, h=150)
        self.assertGreater(overlap(p['box'], SQUARE), 0.02)


class WorkerTest(unittest.TestCase):
    def run_frames(self, frames, cfg=None, fps=10):
        tracker, out = WorkerTracker(cfg), []
        for i, objects in enumerate(frames):
            out.append(tracker.update(i / fps, objects))
        return out

    def test_vest_needs_repeated_links(self):
        p = person(150, 150)
        out = self.run_frames([[p, vest(p)], [p, vest(p)]])
        self.assertFalse(out[0][0]['worker'])
        self.assertTrue(out[1][0]['worker'])

    def test_hat_makes_worker(self):
        p = person(150, 150)
        out = self.run_frames([[p, hat(p)]] * 3)
        self.assertTrue(out[-1][0]['worker'])

    def test_weak_vest_ignored(self):
        p = person(150, 150)
        out = self.run_frames([[p, vest(p, conf=0.3)]] * 10)
        self.assertFalse(any(f[0]['worker'] for f in out))

    def test_hold_and_expire(self):
        p = person(150, 150)
        frames = [[p, vest(p)]] * 3 + [[p]] * 50
        out = self.run_frames(frames)
        self.assertTrue(out[3 + 20][0]['worker'])     # 보호구 소실 2초 뒤에도 유지
        self.assertFalse(out[-1][0]['worker'])        # hold 3초 지나면 해제

    def test_untracked_uses_frame(self):
        p = {**person(150, 150), 'id': None}
        out = self.run_frames([[p, vest(p)]])
        self.assertTrue(out[0][0]['worker'])

    def test_vest_on_other_person_not_linked(self):
        a, b = person(150, 150, tid=1), person(400, 150, tid=2)
        out = self.run_frames([[a, b, vest(b)]] * 3)
        self.assertEqual([p['worker'] for p in out[-1]], [False, True])


class IntruderTest(unittest.TestCase):
    def test_worker_excluded(self):
        cfg = ZoneConfig()
        tracker = WorkerTracker(cfg)
        a, b = person(150, 150, tid=1), person(200, 150, tid=2)
        for i in range(3):
            persons = tracker.update(i / 10, [a, b, vest(b)])
        hit = intruders(persons, {'zone-0': SQUARE}, cfg)
        self.assertEqual([p['id'] for p in hit['zone-0']], [1])

    def test_min_overlap(self):
        cfg = ZoneConfig()
        sliver = {'id': 1, 'box': [299, 150, 339, 270], 'worker': False}   # 2.5% 겹침
        tiny = {'id': 2, 'box': [299.5, 150, 339.5, 270], 'worker': False}  # 1.25% 겹침
        hit = intruders([sliver, tiny], {'z': SQUARE}, cfg)
        self.assertEqual([p['id'] for p in hit['z']], [1])


if __name__ == '__main__':
    unittest.main()
