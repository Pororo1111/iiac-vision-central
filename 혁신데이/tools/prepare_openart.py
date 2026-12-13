"""시나리오에 쓸 프레임을 골라 얼굴을 흐리게 하고 OpenArt·Gemini 입력용으로 gen/openart에 모은다.

plate: 배경(장소) 이미지. 1920x1080으로 가운데 맞춰 자른다.
ref:   피사체(장비·작업자) 참고 이미지. 비율을 유지하고 긴 변을 1536으로 맞춘다.
항목: (출력 이름, 종류, 원본 경로(refs 기준), 자를 영역 x0,y0,x1,y1 비율 또는 None)
사람이 없는 장비 사진(NO_PEOPLE)은 얼굴 검출을 건너뛴다. 장비 부품을 얼굴로 잘못 잡아 흐리기 때문이다.
"""
from pathlib import Path

import cv2

import blur_faces
import imio

ROOT = Path(__file__).resolve().parents[1]
REFS, OUT = ROOT / 'refs', ROOT / 'gen' / 'openart'
TOUR, OFFICIAL, SITE = 'frames/KFXoMOmz8as', 'frames/GnmAA0sSmHA', 'site'

ITEMS = [
    ('s1_plate_departure_hall', 'plate', f'{TOUR}/0125.jpg', None),
    ('s1_plate_departure_hall_alt', 'plate', f'{TOUR}/0133.jpg', None),
    ('s1_ref_aerial_t1', 'ref', f'{OFFICIAL}/0005.jpg', (0, 0.1, 1, 0.9)),
    ('s2_plate_boomlift_gate123', 'plate', f'{SITE}/01_boomlift_palazzani_gate123.jpg', None),
    ('s2_ref_worker_helmet_uniform', 'ref', f'{SITE}/02_worker_helmet_uniform.jpg', None),
    ('s3_plate_open_floor', 'plate', f'{TOUR}/0076.jpg', None),
    ('s3_plate_walkway_corridor', 'plate', f'{TOUR}/0014.jpg', None),
    ('s3_ref_cone_nodes_front', 'ref', f'{SITE}/06_cone_nodes_front.jpg', None),
    ('s3_ref_cone_nodes_side', 'ref', f'{SITE}/07_cone_nodes_side.jpg', None),
    ('s4_plate_passengers_walking', 'plate', f'{TOUR}/0070.jpg', None),
    ('s4_plate_passengers_walking_alt', 'plate', f'{TOUR}/0078.jpg', None),
    ('s4_ref_cone_node_top', 'ref', f'{SITE}/09_cone_nodes_top.jpg', None),
    ('s5_ref_popup_camera_tripod', 'ref', f'{SITE}/10_demo_room_popup_camera.jpg', (0.70, 0.36, 0.84, 0.68)),
    ('s5_ref_demo_room_wide', 'ref', f'{SITE}/10_demo_room_popup_camera.jpg', None),
    ('s6_ref_beacon_tower', 'ref', f'{SITE}/03_beacon_tower_a.jpg', None),
    ('s6_ref_beacon_tower_b', 'ref', f'{SITE}/04_beacon_tower_b.jpg', None),
    ('s6_ref_control_room', 'ref', f'{OFFICIAL}/0019.jpg', (0, 0.1, 1, 0.9)),
]

NO_PEOPLE = {'s1_ref_aerial_t1', 's3_ref_cone_nodes_front', 's3_ref_cone_nodes_side', 's4_ref_cone_node_top',
             's6_ref_beacon_tower', 's6_ref_beacon_tower_b'}


def cover(image, width=1920, height=1080):
    h, w = image.shape[:2]
    scale = max(width / w, height / h)
    image = cv2.resize(image, (round(w * scale), round(h * scale)), interpolation=cv2.INTER_LANCZOS4)
    h, w = image.shape[:2]
    x, y = (w - width) // 2, (h - height) // 2
    return image[y:y + height, x:x + width]


def fit(image, long_side=1536):
    h, w = image.shape[:2]
    scale = long_side / max(w, h)
    return cv2.resize(image, (round(w * scale), round(h * scale)), interpolation=cv2.INTER_LANCZOS4)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for name, kind, source, crop in ITEMS:
        image = imio.read(REFS / source)
        faces = 0 if name in NO_PEOPLE else blur_faces.blur(image)  # 원본 해상도에서 먼저 흐리게 한다.
        if crop:
            h, w = image.shape[:2]
            image = image[round(crop[1] * h):round(crop[3] * h), round(crop[0] * w):round(crop[2] * w)]
        image = cover(image) if kind == 'plate' else fit(image)
        imio.write(OUT / f'{name}.jpg', image, 95)
        print(f'{name}.jpg  {image.shape[1]}x{image.shape[0]}  얼굴 {faces}개 흐림')


if __name__ == '__main__':
    main()
