#!/usr/bin/env python3
"""화재·연기 영상 검색 데모: 사람 없는 화재 영상을 데모 장치로 등록하고, 화재·연기 YOLO 검출 배치로 구간 분석을 기다린다.

setup  : 장치 `demo-fire-search` 생성·등록 → 화재·연기 검출(Roboflow 공개 모델 fire-smoke-detection-yolov11 v2, 호스팅 추론,
         5fps·신뢰도 0.4, 결과는 영상 옆 .rf.json에 캐시) → 박스를 그린 오버레이 영상을 녹화로 등록 →
         탐지 배치(5초, cls fire·smoke) 전송 → 검출 프레임의 원본(박스 없음) 최대 4장 전송 → observer 분석 대기
cleanup: 장치·녹화 파일·분석 결과·원본 프레임·데모 이후 질문 대화를 삭제한다.
실행: .venv/bin/python scripts/fire-search-demo.py setup [--video <mp4>] [--started-at <UTC ISO>]
영상(기본 `.artifacts/demo-media/fire-lockers-30s.mp4`)은 Git에 넣지 않는다. 검출에 중앙 .env의 ROBOFLOW_API_KEY를 쓰며 출력하지 않는다.
IoT·웹캠·MediaMTX는 사용하지 않는다. 장치 토큰은 메모리에서만 쓰고 출력하지 않는다.
"""
import argparse
import base64
from datetime import datetime, timedelta, timezone
import hashlib
import importlib.util
import json
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import time
from urllib import request

import cv2
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from dev import DATA, PG, environment

DEVICE = 'demo-fire-search'
NAME = '화재 감시 데모'
CAMERA = 'lockers'
VIDEO = ROOT / '.artifacts/demo-media/fire-lockers-30s.mp4'
WINDOW = 5.0  # 30초 영상을 6구간으로 나눠 연기 시작·불꽃·잔불을 따로 찾게 한다.
DETECTOR = 'fire-smoke-detection-yolov11/2'  # Roboflow Universe sayed-gamall, CC BY 4.0
SAMPLE_FPS = 5.0
CONFIDENCE = 0.4  # 0.3 근처의 상시 오탐(보관함 위 물체)을 거른다(2026-11-10 시험).
COLORS = {'fire': (40, 120, 255), 'smoke': (215, 205, 200)}  # BGR
KST = timezone(timedelta(hours=9))


def module(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / 'scripts' / file)
    loaded = importlib.util.module_from_spec(spec); spec.loader.exec_module(loaded)
    return loaded


def sql(statement):
    return subprocess.check_output([str(PG / 'psql'), '-v', 'ON_ERROR_STOP=1', '-Atc', statement], env=environment(), text=True).strip()


def cleanup():
    recordings = sql(f"SELECT id::text FROM recordings WHERE device_id='{DEVICE}'").split()
    batches = sql(f"SELECT batch_id::text FROM detection_batches WHERE device_id='{DEVICE}'").split()
    # 질문 대화는 장치와 연결되지 않으므로 데모 장치를 만든 뒤의 대화만 지운다.
    sql(f"""BEGIN;
      DELETE FROM search_conversations WHERE created_at >= coalesce((SELECT created_at FROM devices WHERE device_id='{DEVICE}'), now());
      DELETE FROM recordings WHERE device_id='{DEVICE}';
      DELETE FROM devices WHERE device_id='{DEVICE}'; COMMIT;""")
    for recording in recordings:
        (DATA / 'media/recordings' / (str(uuid.UUID(recording)) + '.mp4')).unlink(missing_ok=True)
    for batch in batches:
        (DATA / 'media/observations' / (str(uuid.UUID(batch)) + '.jpg')).unlink(missing_ok=True)
        shutil.rmtree(DATA / 'media/detection-snapshots' / str(uuid.UUID(batch)), ignore_errors=True)
    print('화재 데모 장치·녹화·분석 결과를 삭제했습니다.')


def detect(video):
    """표본 프레임(SAMPLE_FPS)별 fire·smoke 검출 [{t, objects}]. 같은 영상은 캐시를 다시 쓴다."""
    cache = video.with_suffix('.rf.json')
    if cache.exists():
        return json.loads(cache.read_text())
    key = environment()['ROBOFLOW_API_KEY']
    capture = cv2.VideoCapture(str(video))
    fps = capture.get(cv2.CAP_PROP_FPS)
    step = max(1, round(fps / SAMPLE_FPS))
    frames, index = [], 0
    while True:
        ok, image = capture.read()
        if not ok:
            break
        if index % step == 0:
            h, w = image.shape[:2]
            jpeg = cv2.imencode('.jpg', image, [cv2.IMWRITE_JPEG_QUALITY, 90])[1].tobytes()
            req = request.Request(f'https://detect.roboflow.com/{DETECTOR}?api_key={key}&confidence={round(CONFIDENCE * 100)}',
                                  data=base64.b64encode(jpeg), headers={'Content-Type': 'application/x-www-form-urlencoded'})
            with request.urlopen(req, timeout=60) as response:
                predictions = json.load(response).get('predictions', [])
            objects = []
            for p in predictions:
                box = [(p['x'] - p['width'] / 2) / w, (p['y'] - p['height'] / 2) / h,
                       (p['x'] + p['width'] / 2) / w, (p['y'] + p['height'] / 2) / h]
                box = [round(min(max(v, 0.0), 1.0), 5) for v in box]
                if p['confidence'] >= CONFIDENCE and box[0] < box[2] and box[1] < box[3]:
                    objects.append({'cls': p['class'].lower(), 'score': round(p['confidence'], 4), 'box': box, 'trackId': None})
            frames.append({'t': index / fps, 'objects': objects})
        index += 1
    capture.release()
    result = {'duration': index / fps, 'fps': fps, 'model': 'roboflow:' + DETECTOR, 'frames': frames}
    cache.write_text(json.dumps(result))
    return result


def overlay(video, analysis):
    """현장 장치 송출처럼 검출 박스를 그린 재생용 영상. 각 프레임에 가장 가까운 앞 표본의 검출을 그린다."""
    target = video.with_name(video.stem + '-overlay.mp4')
    capture = cv2.VideoCapture(str(video))
    fps = capture.get(cv2.CAP_PROP_FPS)
    w, h = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH)), int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT))
    temp = target.with_suffix('.raw.mp4')
    writer = cv2.VideoWriter(str(temp), cv2.VideoWriter_fourcc(*'mp4v'), fps, (w, h))
    samples, index = analysis['frames'], 0
    while True:
        ok, image = capture.read()
        if not ok:
            break
        t = index / fps
        near = max((f for f in samples if f['t'] <= t + 1e-6), key=lambda f: f['t'], default=None)
        for o in (near['objects'] if near else []):
            x1, y1, x2, y2 = (round(v * s) for v, s in zip(o['box'], (w, h, w, h)))
            color = COLORS.get(o['cls'], (0, 255, 255))
            cv2.rectangle(image, (x1, y1), (x2, y2), color, 3)
            label = f"{o['cls']} {o['score']:.2f}"
            (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.7, 2)
            top = max(0, y1 - th - 10)
            cv2.rectangle(image, (x1, top), (x1 + tw + 10, top + th + 10), color, -1)
            cv2.putText(image, label, (x1 + 5, top + th + 4), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 0), 2)
        writer.write(image)
        index += 1
    capture.release(); writer.release()
    subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-i', str(temp), '-c:v', 'libx264', '-crf', '22', '-pix_fmt', 'yuv420p',
                    '-movflags', '+faststart', str(target)], check=True)
    temp.unlink()
    return target


def setup(video, started):
    if not video.exists():
        raise SystemExit('영상이 없습니다: ' + str(video))
    cleanup()
    token = secrets.token_hex(32)
    sql(f"INSERT INTO devices(device_id,name,token_hash) VALUES('{DEVICE}','{NAME}','{hashlib.sha256(token.encode()).hexdigest()}')")
    req = request.Request('http://127.0.0.1:8200/api/iot/register', method='POST',
                          data=json.dumps({'deviceId': DEVICE, 'name': NAME}).encode(),
                          headers={'Authorization': 'Bearer ' + token, 'Content-Type': 'application/json'})
    request.urlopen(req, timeout=10).close()

    print('화재·연기 검출 중…', flush=True)
    analysis = detect(video)
    shown = overlay(video, analysis)
    registrar = module('register_recording', 'register-recording.py')
    info = registrar.probe(shown)
    status, recording = registrar.register(shown, DEVICE, CAMERA, started.isoformat(), info['durationSeconds'])
    if status != 200:
        raise SystemExit(f'녹화 등록 실패: {status} {recording}')

    sim = module('simulate_video_iot', 'simulate-video-iot.py')
    batches = sim.batches({**analysis, 'cuts': []}, DEVICE, CAMERA, started, uuid.uuid4(), window=WINDOW)
    capture = cv2.VideoCapture(str(video))
    for batch in batches:
        batch['tracker'] = 'none'
        code, body = sim.send(batch, token)
        if code != 200:
            raise SystemExit(f'탐지 배치 전송 실패: {code} {body}')
        # 검출 프레임의 원본(박스 없음)을 시간상 고르게 최대 4장 보낸다. Gemma는 이것만 본다.
        hits = [f for f in batch['frames'] if f['objects']]
        picks = hits if len(hits) <= 4 else [hits[round((len(hits) - 1) * i / 3)] for i in range(4)]
        for frame in picks:
            seconds = (datetime.fromisoformat(frame['at']) - started).total_seconds()
            jpeg = sim.snapshot_jpeg(capture, analysis['fps'], seconds)
            code, body = sim.send_snapshot(batch, frame['at'], jpeg, token)
            if code != 200:
                raise SystemExit(f'원본 프레임 전송 실패: {code} {body}')
    capture.release()
    detected = sum(1 for f in analysis['frames'] if f['objects'])
    print(f'탐지 배치 {len(batches)}개 전송(검출 프레임 {detected}/{len(analysis["frames"])}), 구간 분석 대기…', flush=True)
    began = time.monotonic()
    while time.monotonic() - began < 900:
        counts = dict(line.split('|') for line in sql(
            f"SELECT status,count(*) FROM observations WHERE device_id='{DEVICE}' GROUP BY status").splitlines())
        if not counts.get('QUEUED') and not counts.get('RUNNING'):
            break
        time.sleep(3)
    rows = sql(f"""SELECT to_char(started_at AT TIME ZONE 'Asia/Seoul','HH24:MI:SS'),status,frame_source,coalesce(fire::text,'-'),
        coalesce(smoke::text,'-'),coalesce(people::text,'-') FROM observations WHERE device_id='{DEVICE}' ORDER BY started_at""")
    first = started.astimezone(KST)
    last = (started + timedelta(seconds=info['durationSeconds'])).astimezone(KST)
    print(json.dumps({'device': DEVICE, 'camera': CAMERA, 'recording': recording['id'], 'observations': counts,
                      'segments(시작|상태|판정 프레임|불|연기|사람)': rows.splitlines(),
                      'videoTimeKst': f'{first:%Y-%m-%d %H:%M:%S} ~ {last:%H:%M:%S}',
                      'elapsedSeconds': round(time.monotonic() - began)}, ensure_ascii=False, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['setup', 'cleanup'])
    parser.add_argument('--video', type=Path, default=VIDEO)
    parser.add_argument('--started-at', help='UTC ISO 8601 가상 촬영 시작 시각(기본: 오늘 01:28:14 KST, 영상 첫 프레임의 시계)')
    args = parser.parse_args()
    if args.command == 'cleanup':
        cleanup()
        return
    if args.started_at:
        started = datetime.fromisoformat(args.started_at)
    else:
        today = datetime.now(KST)
        started = today.replace(hour=1, minute=28, second=14, microsecond=0)
    setup(args.video, started.astimezone(timezone.utc))


if __name__ == '__main__':
    main()
