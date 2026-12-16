#!/usr/bin/env python3
"""관제실 경광등 호스트 워커(V41·V42·V44).

경광등은 중앙 Mac에 USB로 연결된 Raspberry Pi Pico 2 W와 4채널 릴레이 모듈이다. 보드 펌웨어는 firmware/pico-beacon/main.py
(beacon-3, 115200bps 한 줄 명령: `RED|YELLOW|GREEN ON|OFF`·`ALL OFF`·`STATUS ALL`·`VERSION`, GP20 빨강·GP19 노랑·GP18 초록).

0.5초마다 실제 상태를 `POST /internal/ai/beacon/sync`(워커 Bearer)로 보고하고 켤 색을 받아 보드에 적용한다.
한 번에 한 색만 켠다: 비작업자 침입 빨강 > 라이다 1m 이내·판정 불가 노랑 > 정상 감시 초록, 확인 불가면 모두 끈다. 판단은 중앙
Spring이 한다(docs/API.md 침입 기록·침입 경광등 절, 관제실 경광등 색 절).

- 시작할 때와 종료(SIGTERM·SIGINT)할 때 모두 끈다. 중앙에 10초 넘게 연결하지 못하면 모두 끈다.
- 빨강은 한 번 켜면 최소 MIN_ON초 유지해 짧은 끊김에 깜빡이지 않게 한다. 끄는 쪽을 먼저 적용한다.
- 2초마다 STATUS ALL로 실제 상태를 다시 확인한다. 보드가 빠졌다 꽂히면 다시 연결하고 끈 상태부터 시작한다.
- 보드가 main.py 대신 REPL(>>>)에 있으면 소프트 리셋(Ctrl-D)으로 main.py를 다시 실행한다. 단 후보가 하나이거나 경광등으로 확인한
  일련번호(BEACON_SERIAL 또는 이번 실행에서 연결했던 보드)일 때만 보낸다. 다른 Pico를 재시작시키지 않기 위해서다.
  beacon-3 이전 펌웨어나 다른 장치면 오류로 보고한다.
- BEACON_ENABLED=1일 때만 보드를 연다. 아니면 보드를 건드리지 않고 '사용 안 함'만 보고한다.
- 포트(2026-12-07): BEACON_PORT를 주면 그 포트만 쓴다. 비우면 Raspberry Pi 제조사 ID(0x2E8A) USB 시리얼 장치만 후보로 삼고
  (다른 회사 장치에는 아무것도 보내지 않는다) `VERSION beacon-3`에 응답하는 보드를 찾는다. 꽂는 USB 구멍이 바뀌어 포트 이름이
  달라져도 따라가며, 이번 실행에서 연결했던 보드의 일련번호를 먼저 시도한다. BEACON_SERIAL(USB 일련번호)을 주면 그 보드만 쓴다.
  포트는 독점(exclusive)으로 열어 다른 프로그램과 동시에 쓰지 않는다.
- 빨강이 실제로 켜져 있는 동안만 BEACON_SOUND(기본 sound/alarm_3.mp3, 빈 값이면 끔)를 중앙 Mac 스피커로 반복 재생(afplay)하고,
  빨강이 꺼지면 바로 멈춘다. 노랑·초록은 소리가 없다.
"""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time
from urllib import request

import serial
from serial.tools import list_ports

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from dev import environment  # noqa: E402

BASE = os.environ.get('CENTRAL_INTERNAL_URL', 'http://127.0.0.1:8201')
ENV = environment()
TOKEN = ENV['AI_WORKER_TOKEN']
ENABLED = ENV.get('BEACON_ENABLED', '0') == '1'
PORT = ENV.get('BEACON_PORT', '')
SERIAL_NO = ENV.get('BEACON_SERIAL', '')  # 경광등 보드 USB 일련번호(선택)
PICO_VID = 0x2E8A    # Raspberry Pi(Pico 계열 MicroPython 보드) USB 제조사 ID
INTERVAL = 0.1       # 보고·적용 주기(초), 2026-12-16 0.5→0.1
VERIFY = 2.0         # STATUS 재확인 주기(초)
MIN_ON = float(ENV.get('BEACON_MIN_ON_SECONDS', '3'))  # 빨강 최소 켜짐(초)
COLORS = ('RED', 'YELLOW', 'GREEN')
NAMES = {'RED': '빨강', 'YELLOW': '노랑', 'GREEN': '초록'}
FIRMWARE = 'VERSION beacon-3'  # 노랑(GP19)을 지원하는 펌웨어
CENTRAL_LOST = 10.0  # 중앙 연결 실패가 이만큼 이어지면 끈다(초)
SOUND = ENV.get('BEACON_SOUND', 'sound/alarm_3.mp3')
SOUND_GAP = float(ENV.get('BEACON_SOUND_GAP_SECONDS', '1'))  # 반복 재생 사이 간격(초)


def log(message, **fields):
    print(json.dumps({'at': datetime.now(timezone.utc).isoformat(timespec='seconds'), 'message': message, **fields},
                     ensure_ascii=False), flush=True)


def sync(body):
    req = request.Request(BASE + '/internal/ai/beacon/sync', data=json.dumps(body).encode(), method='POST', headers={
        'Authorization': 'Bearer ' + TOKEN, 'Content-Type': 'application/json'})
    with request.urlopen(req, timeout=3) as response:
        return json.loads(response.read())


class Board:
    """Pico 릴레이 보드. 모든 메서드는 실패하면 serial.SerialException/OSError/RuntimeError를 낸다."""

    def __init__(self, port, reset_ok=True):
        self.port = port
        self.reset_ok = reset_ok  # REPL이면 소프트 리셋해도 되는 보드(경광등으로 확인됐거나 후보가 하나)
        self.serial = serial.Serial(port, 115200, timeout=0.3, write_timeout=0.5, exclusive=True)
        time.sleep(0.2)
        self.serial.reset_input_buffer()

    def close(self):
        try:
            self.serial.close()
        except Exception:
            pass

    def lines(self, seconds):
        out, end = [], time.monotonic() + seconds
        while time.monotonic() < end:
            raw = self.serial.readline()
            if raw:
                out.append(raw.decode(errors='replace').strip())
            elif out:
                break
        return out

    def restart_main(self):
        """REPL에 멈춘 보드에서 main.py를 다시 실행한다(소프트 리셋)."""
        log('보드가 REPL 상태라 소프트 리셋합니다', port=self.port)
        self.serial.write(b'\r\x02')
        time.sleep(0.3)
        self.serial.reset_input_buffer()
        self.serial.write(b'\x04')
        if not any(line == 'READY' for line in self.lines(3)):
            raise RuntimeError('소프트 리셋 뒤 READY 응답 없음')

    def command(self, cmd, expect):
        for attempt in range(2):
            self.serial.reset_input_buffer()
            self.serial.write((cmd + '\n').encode())
            got = self.lines(1.0)
            for line in got:
                if line.startswith(expect):
                    return line
            text = ' '.join(got)
            if attempt == 0 and ('>>>' in text or 'Error' in text or 'Traceback' in text):
                if not self.reset_ok:
                    raise RuntimeError(f'{cmd}: REPL 상태로 보이지만 경광등 보드로 확인되지 않아 리셋하지 않음'
                                       f'(BEACON_SERIAL로 지정): {text[:80]}')
                self.restart_main()
                continue
            raise RuntimeError(f'{cmd} 응답 이상: {text[:120] or "응답 없음"}')

    def check_version(self):
        """경광등 펌웨어 beacon-3인지 확인한다. beacon-1은 VERSION을 모르고 beacon-2는 노랑이 없다. 다른 장치는 응답하지 않는다."""
        try:
            line = self.command('VERSION', 'VERSION ')
        except RuntimeError as exc:
            line = str(exc)[:100]
        if line != FIRMWARE:
            raise RuntimeError('경광등 펌웨어 beacon-3 응답 아님(다른 장치이거나 이전 펌웨어면 '
                               'firmware/pico-beacon/main.py 설치): ' + line)

    def status(self):
        """{'RED': 'ON'|'OFF', 'GREEN': ...}"""
        line = self.command('STATUS ALL', 'STATE ')
        found = dict(part.split('=', 1) for part in line[6:].split() if '=' in part)
        return {color: found.get(color, 'UNKNOWN') for color in COLORS}

    def set(self, color, on):
        word = 'ON' if on else 'OFF'
        self.command(f'{color} {word}', f'OK {color} {word}')
        return word

    def all_off(self):
        self.command('ALL OFF', 'OK ALL OFF')
        return {color: 'OFF' for color in COLORS}


class Siren:
    """빨강 경보음. afplay 자식 프로세스로 재생하고, 끝나면 SOUND_GAP초 뒤 다시 재생한다."""

    def __init__(self):
        path = Path(SOUND) if SOUND else None
        self.path = (path if path.is_absolute() else ROOT / path) if path else None
        self.process = None
        self.ended = 0.0
        if self.path and not self.path.is_file():
            log('경보음 파일 없음, 소리 끔', path=str(self.path))
            self.path = None

    def update(self, on):
        if not on:
            self.stop()
            return
        if not self.path:
            return
        if self.process and self.process.poll() is None:
            return
        now = time.monotonic()
        if self.process:
            self.process, self.ended = None, now
        if now - self.ended < SOUND_GAP:
            return
        try:
            self.process = subprocess.Popen(['afplay', str(self.path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            log('경보음 재생', path=self.path.name)
        except OSError as exc:
            log('경보음 재생 실패', error=str(exc)[:200])
            self.path = None

    def stop(self):
        if self.process and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=1)
            except subprocess.TimeoutExpired:
                self.process.kill()
            log('경보음 멈춤')
        self.process, self.ended = None, 0.0


def candidates(known=None):
    """경광등 보드 후보 [(포트, USB 일련번호)]. BEACON_PORT가 있으면 그것만(일련번호 모름). 없으면 Raspberry Pi 제조사 ID USB 시리얼
    장치(macOS /dev/cu.*, Linux /dev/ttyACM*)만, BEACON_SERIAL이 있으면 그 일련번호만. known(이번 실행에서 연결했던 보드)을 먼저 둔다."""
    if PORT:
        return [(PORT, None)] if os.path.exists(PORT) else []
    found = [p for p in list_ports.comports()
             if p.vid == PICO_VID and p.device.startswith(('/dev/cu.', '/dev/ttyACM'))
             and (not SERIAL_NO or p.serial_number == SERIAL_NO)]
    found.sort(key=lambda p: (known is None or p.serial_number != known, p.device))
    return [(p.device, p.serial_number) for p in found]


class Worker:
    def __init__(self):
        self.board = None
        self.serial_no = SERIAL_NO or None  # 경광등으로 확인한 보드 일련번호(재연결 때 먼저 시도)
        self.hint = None                    # 연결 전 보고할 후보 포트
        self.lamps = {color: 'UNKNOWN' for color in COLORS}
        self.error = None
        self.reason = None
        self.red_since = 0.0
        self.verified = 0.0
        self.retry_at = 0.0
        self.backoff = 1.0
        self.central_ok = time.monotonic()
        self.logged_at = 0.0
        self.stopping = False
        self.siren = Siren()

    def report(self):
        return {'state': self.lamps['RED'], 'yellow': self.lamps['YELLOW'], 'green': self.lamps['GREEN'], 'connected': self.board is not None,
                'enabled': ENABLED, 'port': self.board.port if self.board else (self.hint if ENABLED else None),
                'error': self.error, 'reason': self.reason}

    def fail(self, message, repeat_log=True):
        """보드를 놓고 대기 후 다시 찾는다. repeat_log=False면 같은 오류가 이어질 때 기록을 한 번만 남긴다."""
        message = message[:500]
        if repeat_log or self.error != message:
            log('경광등 보드 오류', error=message)
        self.error = message
        if self.board:
            self.board.close()
        self.board = None
        self.lamps = {color: 'UNKNOWN' for color in COLORS}
        self.retry_at = time.monotonic() + self.backoff
        self.backoff = min(self.backoff * 2, 10.0)

    def drop(self, exc):
        self.fail(f'{type(exc).__name__}: {exc}')

    def connect(self):
        """후보 포트를 차례로 열어 경광등 펌웨어(beacon-3)가 응답하는 첫 보드를 쓴다. 이름순 첫 포트에 매달리지 않는다."""
        if self.board or time.monotonic() < self.retry_at:
            return
        ports = candidates(self.serial_no)
        self.hint = ports[0][0] if ports else None
        if not ports:
            msg = '경광등 보드(USB 시리얼)를 찾을 수 없음' + (f'(일련번호 {SERIAL_NO})' if SERIAL_NO else '')
            if self.error != msg:
                log(msg)
            self.error = msg
            self.retry_at = time.monotonic() + self.backoff
            self.backoff = min(self.backoff * 2, 10.0)
            return
        skipped = []
        for port, serial_no in ports:
            board = None
            try:
                board = Board(port, reset_ok=len(ports) == 1 or serial_no is not None and serial_no == self.serial_no)
                board.check_version()
                lamps = board.all_off()
            except Exception as exc:  # noqa: BLE001
                if board:
                    board.close()
                skipped.append(f'{port}: {type(exc).__name__}: {exc}'[:240])
                continue
            self.board, self.lamps, self.hint = board, lamps, port
            self.serial_no = serial_no or self.serial_no
            self.reason, self.error, self.backoff = '보드 연결(초기 꺼짐)', None, 1.0
            self.verified = time.monotonic()
            log('경광등 보드 연결', port=port, serial=serial_no, **({'skipped': skipped} if skipped else {}))
            return
        self.fail(' / '.join(skipped), repeat_log=False)

    def apply(self, red, yellow, green):
        """한 색만 켠다(빨강 > 노랑 > 초록). 끄는 쪽을 먼저 적용해 두 색이 함께 켜지는 순간을 줄인다. 빨강은 최소 MIN_ON초 유지한다."""
        if not self.board:
            return
        now = time.monotonic()
        try:
            if red or self.lamps['RED'] == 'ON' and now - self.red_since < MIN_ON:
                red, yellow, green = True, False, False
            elif yellow:
                green = False
            wanted = {'RED': red, 'YELLOW': yellow, 'GREEN': green}
            changes = sorted([(c, w) for c, w in wanted.items() if self.lamps[c] != ('ON' if w else 'OFF')],
                             key=lambda change: change[1])
            for color, on in changes:
                self.lamps[color] = self.board.set(color, on)
                if color == 'RED' and on:
                    self.red_since, self.reason = now, None
                log(f'경광등 {NAMES[color]} {"켜짐" if on else "꺼짐"}')
            if not changes and now - self.verified >= VERIFY:
                actual = self.board.status()
                if actual != self.lamps:
                    log('경광등 실제 상태가 달라 다시 맞춥니다', expected=self.lamps, actual=actual)
                    self.lamps = actual
                self.verified = now
        except Exception as exc:  # noqa: BLE001
            self.drop(exc)

    def off(self, reason):
        if self.board and any(state != 'OFF' for state in self.lamps.values()):
            try:
                self.lamps = self.board.all_off()
                self.reason = reason
                log('경광등 모두 꺼짐', reason=reason)
            except Exception as exc:  # noqa: BLE001
                self.drop(exc)

    def tick(self):
        if ENABLED:
            self.connect()
        try:
            desired = sync(self.report())
            self.reason = None
            self.central_ok = time.monotonic()
        except Exception as exc:  # noqa: BLE001
            if time.monotonic() - self.central_ok > CENTRAL_LOST:
                self.off('중앙 연결 끊김')
            if time.monotonic() - self.logged_at > 10:
                log('중앙 보고 실패', error=str(exc)[:200])
                self.logged_at = time.monotonic()
            return
        if ENABLED:
            self.apply(bool(desired.get('on')), bool(desired.get('yellow')), bool(desired.get('green')))

    def sound(self):
        self.siren.update(self.board is not None and self.lamps['RED'] == 'ON')

    def shutdown(self, *_):
        self.stopping = True


def main():
    worker = Worker()
    signal.signal(signal.SIGTERM, worker.shutdown)
    signal.signal(signal.SIGINT, worker.shutdown)
    log('경광등 워커 시작', enabled=ENABLED, port=PORT or 'auto', serial=SERIAL_NO or None)
    while not worker.stopping:
        started = time.monotonic()
        worker.tick()
        worker.sound()
        time.sleep(max(0.05, (INTERVAL if ENABLED else 2.0) - (time.monotonic() - started)))
    worker.off('워커 종료')
    worker.siren.stop()
    try:
        sync(worker.report())
    except Exception:  # noqa: BLE001
        pass
    if worker.board:
        worker.board.close()
    log('경광등 워커 종료')


if __name__ == '__main__':
    main()
