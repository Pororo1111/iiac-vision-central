"""2d 쓰러짐 컷: 쓰러짐을 감지한 순간부터 라바콘 4개의 LED를 초록에서 빨강으로 바꾼다.

원본 프레임(video/public/seq/s2c)은 그대로 두고 seq/s2c_red에 새로 쓴다.
사용: .venv\\Scripts\\python 혁신데이\\tools\\cone_alarm.py
"""
from pathlib import Path

import cv2
import numpy as np

import imio

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / 'video' / 'public' / 'seq' / 's2c'
DST = ROOT / 'video' / 'public' / 'seq' / 's2c_red'

FALL = 66  # Booth.tsx의 FALL_2D와 같은 값
RAMP = 6  # 초록 → 빨강으로 바뀌는 프레임 수
BLINK = 16  # 깜빡임 주기(프레임)

# LED 돔 위치 (중심 x, y, 반지름 x, y). 1920x1080 프레임 기준. 카메라는 고정이다.
DOMES = [(683, 442, 34, 26), (1336, 440, 34, 26), (515, 682, 52, 40), (1445, 686, 52, 40)]


def recolor(img: np.ndarray, amount: float, glow: float) -> np.ndarray:
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV).astype(np.float32)
    h, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    green = ((h > 45) & (h < 100) & (s > 40)).astype(np.float32)
    area = np.zeros(h.shape, np.float32)
    for cx, cy, rx, ry in DOMES:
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
        light = np.zeros(h.shape, np.float32)
        for cx, cy, rx, ry in DOMES:
            cv2.ellipse(light, (cx, cy), (int(rx * 1.6), int(ry * 1.5)), 0, 0, 360, 1.0, -1)
        light = cv2.GaussianBlur(light, (0, 0), 14) * glow * 0.45
        red = np.array([40, 40, 255], np.float32)
        res = res + (red - res) * (light[..., None] * 0.6)
    return np.clip(res, 0, 255).astype(np.uint8)


def main() -> None:
    DST.mkdir(exist_ok=True)
    frames = sorted(SRC.glob('*.jpg'))
    for i, path in enumerate(frames):
        img = imio.read(path)
        if i >= FALL:
            t = min(1.0, (i - FALL) / RAMP)
            phase = ((i - FALL) % BLINK) / BLINK
            pulse = 0.55 + 0.45 * (0.5 + 0.5 * np.cos(phase * 2 * np.pi))
            img = recolor(img, t, t * pulse)
        imio.write(DST / path.name, img, 92)
    print(f'{len(frames)}장 → {DST}')


if __name__ == '__main__':
    main()
