"""경보 장면에서 라바콘 4개의 LED를 초록에서 빨강으로 바꾼다.

- s2c (2d 쓰러짐): 쓰러짐을 감지한 순간부터 빨강.
- v2c_2 (2c 면세점 앞 바닥 보수): 여객이 구역으로 다가오는 장면이라, AIoT 라이다가 먼저 잡아 처음부터 끝까지 빨강.
원본 프레임(video/public/seq/<이름>)은 그대로 두고 seq/<이름>_red에 새로 쓴다.
사용: .venv\\Scripts\\python 혁신데이\\tools\\cone_alarm.py [s2c|v2c_2]  (생략하면 전부)
"""
import sys
from pathlib import Path

import cv2
import numpy as np

import imio

ROOT = Path(__file__).resolve().parent.parent
SEQ = ROOT / 'video' / 'public' / 'seq'

# start: 빨강이 시작되는 프레임, ramp: 초록 → 빨강 전환 프레임 수(0이면 바로 빨강), blink: 깜빡임 주기(프레임)
# domes: LED 돔 위치 (중심 x, y, 반지름 x, y). 1920x1080 프레임 기준. 두 장면 모두 카메라는 고정이다.
SCENES = {
    # start는 Booth.tsx의 FALL_2D와 같은 값
    's2c': dict(start=66, ramp=6, blink=16,
                domes=[(683, 442, 34, 26), (1336, 440, 34, 26), (515, 682, 52, 40), (1445, 686, 52, 40)]),
    # 2c는 클립을 0.5배속으로 재생하므로 깜빡임 주기를 절반으로 둔다
    # vmin: 돔 앞을 지나는 여객의 카키색 재킷(어두운 초록)은 빼고 밝은 LED만 바꾼다
    'v2c_2': dict(start=0, ramp=0, blink=8, vmin=100,
                  domes=[(918, 472, 22, 16), (1422, 503, 26, 20), (542, 595, 34, 24), (1338, 683, 46, 32)]),
}


def recolor(img: np.ndarray, domes: list, amount: float, glow: float, vmin: int = 0) -> np.ndarray:
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV).astype(np.float32)
    h, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    green = ((h > 45) & (h < 100) & (s > 40) & (v > vmin)).astype(np.float32)
    area = np.zeros(h.shape, np.float32)
    for cx, cy, rx, ry in domes:
        cv2.ellipse(area, (cx, cy), (int(rx * 1.5), int(ry * 1.6)), 0, 0, 360, 1.0, -1)
    area = cv2.GaussianBlur(area, (0, 0), 4)
    mask = green * area * amount
    out = hsv.copy()
    out[..., 0] = np.where(mask > 0.02, 0.0, h)  # 빨강
    out[..., 1] = s + (np.maximum(s, 200) - s) * mask
    out[..., 2] = v + (np.minimum(v * 1.08, 255) - v) * mask
    res = cv2.cvtColor(out.astype(np.uint8), cv2.COLOR_HSV2BGR).astype(np.float32)
    res = img.astype(np.float32) * (1 - mask[..., None]) + res * mask[..., None]

    # 돔 주변과 바닥에 번지는 빨간 빛
    if glow > 0:
        # 사람이 돔을 가리면 그만큼 번짐도 줄인다(가린 사람 몸에 빨간 빛이 묻지 않게)
        light = np.zeros(h.shape, np.float32)
        for cx, cy, rx, ry in domes:
            dome = np.zeros(h.shape, np.uint8)
            cv2.ellipse(dome, (cx, cy), (int(rx * 1.5), int(ry * 1.6)), 0, 0, 360, 1, -1)
            seen = min(1.0, float((green * dome).sum()) / (rx * ry * 0.8))
            cv2.ellipse(light, (cx, cy), (int(rx * 1.6), int(ry * 1.5)), 0, 0, 360, seen, -1)
        light = cv2.GaussianBlur(light, (0, 0), 14) * glow * 0.45
        red = np.array([40, 40, 255], np.float32)
        res = res + (red - res) * (light[..., None] * 0.6)
    return np.clip(res, 0, 255).astype(np.uint8)


def run(name: str, start: int, ramp: int, blink: int, domes: list, vmin: int = 0) -> None:
    src, dst = SEQ / name, SEQ / f'{name}_red'
    dst.mkdir(exist_ok=True)
    frames = sorted(src.glob('*.jpg'))
    for i, path in enumerate(frames):
        img = imio.read(path)
        if i >= start:
            t = 1.0 if ramp == 0 else min(1.0, (i - start) / ramp)
            phase = ((i - start) % blink) / blink
            pulse = 0.55 + 0.45 * (0.5 + 0.5 * np.cos(phase * 2 * np.pi))
            img = recolor(img, domes, t, t * pulse, vmin)
        imio.write(dst / path.name, img, 92)
    print(f'{len(frames)}장 → {dst}')


def main() -> None:
    for name in sys.argv[1:] or SCENES:
        run(name, **SCENES[name])


if __name__ == '__main__':
    main()
