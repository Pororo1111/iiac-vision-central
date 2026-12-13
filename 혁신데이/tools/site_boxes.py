"""1c·2c 현장 사진에 후보 모델을 돌려 감지 박스 좌표(화면 비율)를 출력한다.

사용: .venv\\Scripts\\python 혁신데이\\tools\\site_boxes.py stills/v1c_1.jpg stills/s1c_2.jpg ...
결과는 scenes.ts의 siteBoxes에 옮겨 적는다.
"""
import sys
from pathlib import Path

from ultralytics import YOLO

import imio

ROOT = Path(__file__).resolve().parent.parent
REPO = ROOT.parent
MODEL = REPO / '.artifacts' / 'downloads' / 'model-b7bbf8a0-20261207' / 'model-b7bbf8a0-20261207.pt'


def main() -> None:
    model = YOLO(str(MODEL))
    for name in sys.argv[1:]:
        img = imio.read(ROOT / 'video' / 'public' / name)
        h, w = img.shape[:2]
        res = model.predict(img, conf=0.35, verbose=False)[0]
        print(f'== {name}')
        for b in res.boxes:
            x1, y1, x2, y2 = b.xyxy[0].tolist()
            cls = model.names[int(b.cls)]
            print(
                f'  {cls:13s} {float(b.conf):.2f}  x: {x1 / w:.3f}, y: {y1 / h:.3f}, w: {(x2 - x1) / w:.3f}, h: {(y2 - y1) / h:.3f}'
            )


if __name__ == '__main__':
    main()
