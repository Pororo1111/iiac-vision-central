"""자동 파이프라인 판별 작업(ai-worker/auto_fp.py)과 기억 결정 규칙의 단위 검사. 중앙·Ollama·Claude·YOLO 없이 실행된다.

실행: .venv/bin/python tests/test_auto_fp.py
"""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'ai-worker'))
import auto_fp  # noqa: E402
import fp_memory  # noqa: E402


def match(source, label, similarity):
    return {'id': source + label, 'source': source, 'label': label, 'similarity': similarity}


class Decide(unittest.TestCase):
    def test_gemma_cases_never_decide_directly(self):
        self.assertIsNone(fp_memory.decide([match('GEMMA', 'false', 0.99)]))
        # Gemma 사례가 더 비슷해도 사람·Claude 사례끼리만 비교한다.
        label, top, _ = fp_memory.decide([match('GEMMA', 'false', 0.99), match('CLAUDE', 'real', 0.95)])
        self.assertEqual((label, top['source']), ('real', 'CLAUDE'))
        label, _, _ = fp_memory.decide([match('ADMIN', 'false', 0.9), match('CLAUDE', 'real', 0.8)])
        self.assertEqual(label, 'false')


class Pipeline(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.image = Path(self.tmp.name) / 'frame.jpg'
        Image.new('RGB', (200, 100), 'gray').save(self.image)

    def photo(self, key, gemma=()):
        return {'key': key, 'id': 'fp-' + key, 'path': str(self.image), 'capturedAt': '2026-10-21T09:00:00Z', 'deviceId': 'd', 'cameraId': 'c',
                'candidates': [{'cls': 'safety_vest', 'score': 0.7, 'box': [0.1, 0.1, 0.4, 0.8], 'source': 'device'},
                               {'cls': 'hard_hat', 'score': 0.5, 'box': [0.6, 0.1, 0.7, 0.2], 'source': 'model'}],
                'drafts': [{'cls': 'person', 'score': 0.9, 'box': [0.05, 0.05, 0.45, 0.95], 'id': 'P1'},
                           {'cls': 'person', 'score': 0.4, 'box': [0.5, 0.5, 0.9, 0.95], 'id': 'P2'},
                           {'cls': 'traffic_cone', 'score': 0.8, 'box': [0.8, 0.6, 0.9, 0.9], 'id': 'C1'}],
                'gemma': list(gemma)}

    def test_gemma_reuses_existing_verdicts_and_excludes_unsure(self):
        stored = [{'index': 1, 'cls': 'safety_vest', 'box': [0.1, 0.1, 0.4, 0.8], 'verdict': 'false', 'seen': '셔츠', 'method': 'rag'}]
        calls = []

        def judge(_, image, obj, attempt):
            calls.append(obj['cls'])
            return {'verdict': 'real' if obj['cls'] == 'hard_hat' else 'unsure', 'seen': '안전모', 'method': 'gemma'}

        with mock.patch.object(auto_fp.fp_check, 'judge', judge):
            verdicts, detail = auto_fp.judge_gemma([self.photo('a', stored), self.photo('b')])
        # a: 조끼는 오탐 확인 판정을 그대로 쓰고 안전모만 묻는다. b: 둘 다 묻고, 조끼 unsure라 제외한다.
        self.assertEqual(calls, ['hard_hat', 'safety_vest', 'hard_hat'])
        self.assertEqual((detail['reused'], detail['gemmaCalls']), (1, 3))
        self.assertEqual({n: b['v'] for n, b in verdicts['a']['boxes'].items()}, {1: 'F', 2: 'R'})
        self.assertFalse(verdicts['a']['exclude'])
        self.assertTrue(verdicts['b']['exclude'])

    def test_connection_failure_fails_whole_run(self):
        with mock.patch.object(auto_fp.fp_check, 'judge', side_effect=ConnectionError('Gemma(Ollama) 연결 실패')):
            with self.assertRaises(ConnectionError):
                auto_fp.judge_gemma([self.photo('a')])

    def test_dataset_keeps_real_boxes_and_drops_wrong_drafts(self):
        verdicts = {key: {'boxes': {1: {'v': 'F', 'seen': ''}, 2: {'v': 'R', 'seen': ''}}, 'drop': ['P2'], 'exclude': False, 'note': ''}
                    for key in ('1021_0900_a', '1021_0901_b', '1021_0902_c')}
        verdicts['1021_0902_c']['exclude'] = True
        photos = [self.photo(key) for key in verdicts]
        with mock.patch.object(auto_fp, 'DATASETS', Path(self.tmp.name) / 'datasets'):
            dataset, placed, reason = auto_fp.build_dataset('20261021', photos, verdicts, 'Gemma')
        self.assertIsNone(reason)
        self.assertEqual(dataset['name'], 'auto-fp-20261021')
        self.assertEqual(sorted(placed), ['1021_0900_a', '1021_0901_b'])  # 제외한 사진은 넣지 않는다
        self.assertEqual(sorted(split for split, _ in placed.values()), ['train', 'val'])
        split, name = placed['1021_0900_a']
        lines = (Path(dataset['yamlPath']).parent / 'labels' / split / (name[:-4] + '.txt')).read_text().split('\n')
        # 사람 P1·콘 C1·정탐 안전모만 남는다(오탐 조끼, drop한 P2는 없음).
        self.assertEqual(sorted(line.split()[0] for line in lines if line), ['0', '2', '3'])

    def test_single_minute_still_has_train_and_val(self):
        verdicts = {f'1021_0955_{i}': {'boxes': {1: {'v': 'R', 'seen': ''}, 2: {'v': 'R', 'seen': ''}}, 'drop': [], 'exclude': False, 'note': ''}
                    for i in range(7)}
        photos = [self.photo(key) for key in verdicts]
        for day in ('20261021', '20261022', '20261023', '20261024', '20261025', '20261026', '20261027', '20261028', '20261029'):
            with mock.patch.object(auto_fp, 'DATASETS', Path(self.tmp.name) / 'datasets'):
                dataset, placed, reason = auto_fp.build_dataset(day, photos, verdicts, 'Gemma')
            self.assertIsNone(reason, day)
            self.assertEqual(sorted(set(split for split, _ in placed.values())), ['train', 'val'], day)

    def test_claude_answer_check(self):
        expected = {'k1': [1, 2], 'k2': [1]}
        parsed = {'photos': {'k1': {'boxes': {'1': {'v': 'F', 'seen': '셔츠'}, '2': 'R'}, 'drop': ['P1'], 'exclude': False},
                             'k2': {'boxes': {'1': {'v': 'X'}}}}}
        valid = auto_fp.check(parsed, expected, {'k1': {'P1'}, 'k2': set()})
        self.assertEqual(list(valid), ['k1'])  # 잘못된 판정 값의 사진은 버린다
        self.assertEqual(valid['k1']['drop'], ['P1'])
        self.assertEqual(auto_fp.check({'photos': {'k2': {'boxes': {'1': 'D'}}}}, {'k2': [1]})['k2']['exclude'], True)
        self.assertEqual(auto_fp.check({'photos': {'k1': {'boxes': {'1': 'R', '2': 'R'}, 'drop': ['P9']}}}, {'k1': [1, 2]}, {'k1': {'P1'}}), {})


if __name__ == '__main__':
    unittest.main(verbosity=2)
