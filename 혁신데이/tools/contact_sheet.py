"""프레임 폴더를 번호 붙은 모아보기 이미지로 만든다. 사용: python contact_sheet.py <프레임폴더> [열=6] [행=5]"""
import sys
from pathlib import Path

import cv2

import imio
import numpy as np

W, H = 384, 216


def main() -> None:
    src = Path(sys.argv[1])
    cols = int(sys.argv[2]) if len(sys.argv) > 2 else 6
    rows = int(sys.argv[3]) if len(sys.argv) > 3 else 5
    out = src.parents[1] / 'sheets'
    out.mkdir(exist_ok=True)
    files = sorted(src.glob('*.jpg'))
    for page, start in enumerate(range(0, len(files), cols * rows)):
        sheet = np.zeros((rows * H, cols * W, 3), np.uint8)
        for i, path in enumerate(files[start:start + cols * rows]):
            tile = cv2.resize(imio.read(path), (W, H))
            cv2.rectangle(tile, (0, 0), (80, 34), (0, 0, 0), -1)
            cv2.putText(tile, path.stem, (4, 26), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 255), 2)
            sheet[i // cols * H:(i // cols + 1) * H, i % cols * W:(i % cols + 1) * W] = tile
        imio.write(out / f"{src.name}_{page + 1}.jpg", sheet)
    print(out)


if __name__ == '__main__':
    main()
