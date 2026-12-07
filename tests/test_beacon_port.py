"""경광등 워커(ai-worker/beacon.py)의 보드 포트 선택 단위 검사. 실제 보드·중앙 없이 실행된다(가짜 포트 목록·가짜 보드).

USB 시리얼 장치가 여럿이어도 경광등 펌웨어(beacon-3)가 응답하는 보드를 찾는지, 다른 회사 장치·확인 안 된 Pico를 건드리지 않는지,
꽂는 구멍이 바뀌어 포트 이름이 달라져도 같은 보드를 다시 찾는지 확인한다(2026-12-07).

실행: .venv/bin/python tests/test_beacon_port.py
"""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'ai-worker'))
import beacon  # noqa: E402

PI = 0x2E8A


def port(device, serial_no, vid=PI):
    return SimpleNamespace(device=device, serial_number=serial_no, vid=vid)


class FakeBoard:
    """포트별 동작: 'beacon'(beacon-3 응답), 'silent'(응답 없음), 'busy'(열기 실패)."""
    behavior = {}
    opened = []

    def __init__(self, port_name, reset_ok=True):
        FakeBoard.opened.append((port_name, reset_ok))
        if self.behavior.get(port_name) == 'busy':
            raise beacon.serial.SerialException('Could not exclusively lock port')
        self.port = port_name
        self.closed = False

    def check_version(self):
        if self.behavior.get(self.port) != 'beacon':
            raise RuntimeError('경광등 펌웨어 beacon-3 응답 아님: VERSION 응답 이상: 응답 없음')

    def all_off(self):
        return {color: 'OFF' for color in beacon.COLORS}

    def close(self):
        self.closed = True


class PortSelection(unittest.TestCase):
    def setUp(self):
        FakeBoard.behavior, FakeBoard.opened = {}, []
        self.ports = []
        self.logs = []
        patches = [
            mock.patch.object(beacon, 'Board', FakeBoard),
            mock.patch.object(beacon.list_ports, 'comports', lambda: list(self.ports)),
            mock.patch.object(beacon, 'log', lambda message, **fields: self.logs.append((message, fields))),
            mock.patch.object(beacon, 'PORT', ''),
            mock.patch.object(beacon, 'SERIAL_NO', ''),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def connect(self, worker):
        worker.retry_at = 0
        worker.connect()
        return worker

    def test_skips_other_pico_sorted_first(self):
        """이름순으로 앞선 다른 Pico(라이다 노드 등)가 있어도 경광등 보드에 연결한다(이전에는 앞 포트만 계속 시도)."""
        self.ports = [port('/dev/cu.usbmodem8344401', 'beacon-sn'), port('/dev/cu.usbmodem1101', 'lidar-sn')]
        FakeBoard.behavior = {'/dev/cu.usbmodem8344401': 'beacon', '/dev/cu.usbmodem1101': 'silent'}
        worker = self.connect(beacon.Worker())
        self.assertEqual(worker.board.port, '/dev/cu.usbmodem8344401')
        self.assertEqual(worker.serial_no, 'beacon-sn')
        self.assertIsNone(worker.error)
        self.assertEqual([p for p, _ in FakeBoard.opened], ['/dev/cu.usbmodem1101', '/dev/cu.usbmodem8344401'])
        # 여러 후보 중 확인 안 된 보드에는 소프트 리셋을 허락하지 않는다
        self.assertEqual([r for _, r in FakeBoard.opened], [False, False])
        connected = [f for m, f in self.logs if m == '경광등 보드 연결'][0]
        self.assertEqual(len(connected['skipped']), 1)

    def test_ignores_non_raspberry_pi_devices(self):
        """다른 회사 USB 시리얼 장치(아두이노·Jetson 등)와 /dev/tty.* 짝은 열지 않는다."""
        self.ports = [port('/dev/cu.usbmodem1101', 'x', vid=0x0955), port('/dev/tty.usbmodem8344401', 'beacon-sn'),
                      port('/dev/cu.usbmodem8344401', 'beacon-sn')]
        FakeBoard.behavior = {'/dev/cu.usbmodem8344401': 'beacon'}
        worker = self.connect(beacon.Worker())
        self.assertEqual([p for p, _ in FakeBoard.opened], ['/dev/cu.usbmodem8344401'])
        self.assertEqual(worker.board.port, '/dev/cu.usbmodem8344401')
        self.assertTrue(FakeBoard.opened[0][1], '후보가 하나면 REPL 소프트 리셋을 허락한다')

    def test_follows_board_to_new_usb_port(self):
        """뽑았다가 다른 구멍에 꽂아 포트 이름이 바뀌어도, 확인했던 일련번호를 먼저 시도해 다시 연결한다."""
        self.ports = [port('/dev/cu.usbmodem8344401', 'beacon-sn')]
        FakeBoard.behavior = {'/dev/cu.usbmodem8344401': 'beacon'}
        worker = self.connect(beacon.Worker())
        worker.drop(OSError(6, 'Device not configured'))
        self.assertIsNone(worker.board)
        self.ports = []
        self.connect(worker)
        self.assertIn('찾을 수 없음', worker.error)
        self.ports = [port('/dev/cu.usbmodem1101', 'lidar-sn'), port('/dev/cu.usbmodem2201', 'beacon-sn')]
        FakeBoard.behavior = {'/dev/cu.usbmodem1101': 'silent', '/dev/cu.usbmodem2201': 'beacon'}
        FakeBoard.opened = []
        self.connect(worker)
        self.assertEqual(worker.board.port, '/dev/cu.usbmodem2201')
        self.assertEqual(FakeBoard.opened, [('/dev/cu.usbmodem2201', True)], '아는 보드를 먼저, 리셋 허락으로 연다')

    def test_serial_setting_limits_candidates(self):
        """BEACON_SERIAL을 주면 그 일련번호 보드만 쓴다."""
        self.ports = [port('/dev/cu.usbmodem1101', 'other-sn'), port('/dev/cu.usbmodem2201', 'beacon-sn')]
        FakeBoard.behavior = {'/dev/cu.usbmodem1101': 'beacon', '/dev/cu.usbmodem2201': 'beacon'}
        with mock.patch.object(beacon, 'SERIAL_NO', 'beacon-sn'):
            worker = self.connect(beacon.Worker())
        self.assertEqual(worker.board.port, '/dev/cu.usbmodem2201')
        self.assertEqual(FakeBoard.opened, [('/dev/cu.usbmodem2201', True)])

    def test_no_beacon_reports_each_port_and_logs_once(self):
        """경광등이 없으면 포트별 이유를 오류로 보고하고, 같은 오류는 기록을 한 번만 남기며 다시 시도한다."""
        self.ports = [port('/dev/cu.usbmodem1101', 'a'), port('/dev/cu.usbmodem2201', 'b')]
        FakeBoard.behavior = {'/dev/cu.usbmodem1101': 'silent', '/dev/cu.usbmodem2201': 'busy'}
        worker = beacon.Worker()
        for _ in range(3):
            self.connect(worker)
        self.assertIsNone(worker.board)
        self.assertIn('/dev/cu.usbmodem1101', worker.error)
        self.assertIn('/dev/cu.usbmodem2201', worker.error)
        self.assertEqual(sum(1 for m, _ in self.logs if m == '경광등 보드 오류'), 1)
        self.assertEqual(len(FakeBoard.opened), 6)
        self.assertEqual(worker.report()['port'], '/dev/cu.usbmodem1101')

    def test_fixed_port_setting(self):
        """BEACON_PORT를 주면 그 포트만 쓰고, 없으면 찾을 수 없음으로 보고한다."""
        FakeBoard.behavior = {'/dev/cu.fixed': 'beacon'}
        with mock.patch.object(beacon, 'PORT', '/dev/cu.fixed'), \
                mock.patch.object(beacon.os.path, 'exists', lambda path: path == '/dev/cu.fixed'):
            worker = self.connect(beacon.Worker())
        self.assertEqual(worker.board.port, '/dev/cu.fixed')
        with mock.patch.object(beacon, 'PORT', '/dev/cu.gone'):
            worker = self.connect(beacon.Worker())
        self.assertIsNone(worker.board)
        self.assertIn('찾을 수 없음', worker.error)


class FakeSerial:
    """REPL(>>>)에 멈춘 MicroPython 보드 흉내. Ctrl-D(소프트 리셋)를 받으면 main.py가 다시 실행된다."""

    def __init__(self, *args, **kwargs):
        self.kwargs = kwargs
        self.written = []
        self.queue = []
        self.main = False

    def reset_input_buffer(self):
        self.queue = []

    def write(self, data):
        self.written.append(data)
        if data == b'\x04':
            self.main = True
            self.queue.append(b'READY\r\n')
        elif data == b'VERSION\n':
            self.queue.append(b'VERSION beacon-3\r\n' if self.main else b'>>> \r\n')

    def readline(self):
        return self.queue.pop(0) if self.queue else b''

    def close(self):
        pass


class SoftReset(unittest.TestCase):
    def setUp(self):
        patches = [mock.patch.object(beacon.serial, 'Serial', FakeSerial), mock.patch.object(beacon.time, 'sleep', lambda s: None),
                   mock.patch.object(beacon, 'log', lambda *a, **k: None)]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def test_opens_exclusively(self):
        self.assertTrue(beacon.Board('/dev/cu.x').serial.kwargs.get('exclusive'))

    def test_resets_only_confirmed_board(self):
        board = beacon.Board('/dev/cu.x', reset_ok=False)
        with self.assertRaisesRegex(RuntimeError, '리셋하지 않음'):
            board.check_version()
        self.assertNotIn(b'\x04', board.serial.written)
        board = beacon.Board('/dev/cu.x', reset_ok=True)
        board.check_version()
        self.assertIn(b'\x04', board.serial.written)


if __name__ == '__main__':
    unittest.main()
