"""얼굴 흐림 처리. 외부 서비스(Gemini, OpenArt)에는 이 처리를 거친 이미지만 올린다.

단독 실행: refs/frames 전체를 refs/blurred로 처리한다.
작은 얼굴·옆얼굴은 놓칠 수 있으니 결과를 눈으로 확인한다.
"""
import urllib.request
from pathlib import Path

import cv2
import numpy as np

import imio

ROOT = Path(__file__).resolve().parents[1]
SRC, DST = ROOT / 'refs' / 'frames', ROOT / 'refs' / 'blurred'
MODEL = ROOT / 'refs' / 'models' / 'face_detection_yunet_2023mar.onnx'
MODEL_URL = ('https://github.com/opencv/opencv_zoo/raw/main/models/'
             'face_detection_yunet/face_detection_yunet_2023mar.onnx')
_detector = None


def detector():
    global _detector
    if _detector is None:
        if not MODEL.exists():
            MODEL.parent.mkdir(parents=True, exist_ok=True)
            urllib.request.urlretrieve(MODEL_URL, MODEL)
        # 한글 경로를 피하려고 모델을 메모리로 읽어 넘긴다.
        _detector = cv2.FaceDetectorYN.create(
            'onnx', np.fromfile(str(MODEL), np.uint8), np.array([], np.uint8), (320, 320), 0.3)
    return _detector


def blur(image) -> int:
    """이미지 안의 얼굴을 제자리에서 흐리게 하고 처리한 개수를 돌려준다."""
    height, width = image.shape[:2]
    det = detector()
    det.setInputSize((width, height))
    _, faces = det.detect(image)
    count = 0
    for face in faces if faces is not None else []:
        x, y, w, h = (int(v) for v in face[:4])
        pad = int(max(w, h) * 0.35)
        x0, y0 = max(x - pad, 0), max(y - pad, 0)
        x1, y1 = min(x + w + pad, width), min(y + h + pad, height)
        if x1 <= x0 or y1 <= y0:
            continue
        kernel = max((x1 - x0) // 2, 15) | 1
        image[y0:y1, x0:x1] = cv2.GaussianBlur(image[y0:y1, x0:x1], (kernel, kernel), 0)
        count += 1
    return count


def main() -> None:
    total = 0
    for path in sorted(SRC.rglob('*.jpg')):
        image = imio.read(path)
        if image is None:
            continue
        total += blur(image)
        target = DST / path.relative_to(SRC)
        target.parent.mkdir(parents=True, exist_ok=True)
        imio.write(target, image)
    print(f'얼굴 {total}개를 흐리게 처리했습니다: {DST}')


if __name__ == '__main__':
    main()
