"""한글 경로에서도 동작하는 이미지 읽기·쓰기. (Windows의 cv2.imread는 한글 경로를 못 읽는다)"""
from pathlib import Path

import cv2
import numpy as np


def read(path: Path):
    return cv2.imdecode(np.fromfile(str(path), np.uint8), cv2.IMREAD_COLOR)


def write(path: Path, image, quality: int = 92) -> None:
    ok, data = cv2.imencode(path.suffix, image, [cv2.IMWRITE_JPEG_QUALITY, quality])
    if not ok:
        raise RuntimeError(f'저장 실패: {path}')
    data.tofile(str(path))
