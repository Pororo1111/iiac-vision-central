# Raspberry Pi Pico 2 W (MicroPython) 관제실 경광등 릴레이 보드 펌웨어 beacon-3(노랑 추가).
# 중앙 Mac이 USB 시리얼(115200bps)로 한 줄 명령을 보내 4채널 릴레이 모듈(High Level Trigger)의 색을 켜고 끈다.
# 보드에 main.py로 저장하면 부팅 시 자동 실행된다. 중앙 워커는 ai-worker/beacon.py.
#
# 명령(대소문자 무시)           응답
#   RED ON | RED OFF            OK RED ON | OK RED OFF
#   YELLOW ON | YELLOW OFF      OK YELLOW ON | OK YELLOW OFF
#   GREEN ON | GREEN OFF        OK GREEN ON | OK GREEN OFF
#   ALL OFF                     OK ALL OFF
#   STATUS ALL                  STATE GREEN=OFF RED=OFF YELLOW=OFF
#   VERSION                     VERSION beacon-3
#   ON | OFF | TOGGLE | STATUS  이전 펌웨어 호환(초록 GP18): OK ON | OK OFF | OK TOGGLE | STATE ON|OFF
#   그 밖                       ERR UNKNOWN:<명령>

import sys
from machine import Pin

ACTIVE_LOW = False                  # 모듈 점퍼가 High Level Trigger
PINS = {"GREEN": 18, "YELLOW": 19, "RED": 20}  # 사용자 확인: 초록·빨강 2026-10-31, 노랑 2026-11-08. GP21은 쓰지 않는다.

relays = {name: Pin(number, Pin.OUT) for name, number in PINS.items()}


def put(name, on):
    relays[name].value((0 if on else 1) if ACTIVE_LOW else (1 if on else 0))


def get(name):
    value = relays[name].value()
    return value == 0 if ACTIVE_LOW else value == 1


def word(on):
    return "ON" if on else "OFF"


# 시작 시 항상 모두 끈다(안전)
for name in relays:
    put(name, False)

print("READY")

buf = ""
while True:
    ch = sys.stdin.read(1)  # USB 시리얼에서 한 글자씩 읽기(블로킹)
    if ch not in ("\n", "\r"):
        buf = buf + ch if len(buf) < 64 else ""
        continue
    words = buf.strip().upper().split()
    buf = ""
    if not words:
        continue
    if words == ["ON"] or words == ["OFF"]:
        put("GREEN", words[0] == "ON")
        print("OK " + words[0])
    elif words == ["TOGGLE"]:
        put("GREEN", not get("GREEN"))
        print("OK TOGGLE")
    elif words == ["STATUS"]:
        print("STATE " + word(get("GREEN")))
    elif words == ["STATUS", "ALL"]:
        print("STATE " + " ".join(name + "=" + word(get(name)) for name in sorted(relays)))
    elif words == ["ALL", "OFF"]:
        for name in relays:
            put(name, False)
        print("OK ALL OFF")
    elif words == ["VERSION"]:
        print("VERSION beacon-3")
    elif len(words) == 2 and words[0] in relays and words[1] in ("ON", "OFF"):
        put(words[0], words[1] == "ON")
        print("OK " + words[0] + " " + words[1])
    else:
        print("ERR UNKNOWN:" + " ".join(words))
