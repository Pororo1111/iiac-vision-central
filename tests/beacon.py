"""침입 경광등·침입 목록(V41)을 실제 PostgreSQL로 검증한다.

- GET /api/beacon `on`·causes: 열린 비작업자 침입(START 뒤 END 없음)이면 켠다. 테스트 카메라(test-video*), 오프라인·RUNNING 아님,
  최대 유지 시간 초과, 관리자 끄기 이전 시작은 제외한다. POST /api/beacon/silence는 CSRF가 필요하다.
- POST /internal/ai/beacon/sync: 워커 Bearer, 상태 변화만 beacon_log에 남긴다.
- GET /api/intrusions: 시작·종료 짝(ENDED·ACTIVE·NO_END), 테스트 카메라 제외 옵션, 대표 사진(±5초 원본)과 /thumbnail.
- heartbeat signalLight(V44): 장치 색 RED·YELLOW·GREEN을 한 색으로 합치고(빨강 > 노랑 > 초록), 관리자 끄기(색·사유 변화 시 해제)·30초 만료·입력 검증,
  판정 불가 카메라는 노랑으로 보지 않고 `unknown`으로만 표시.

경광등 상태는 전역 하나라 실행 중인 ai-worker/beacon.py가 실제 보드를 켤 수 있다. 실행 전에 beacon 워커를 멈추면 보드를
건드리지 않는다(테스트는 /api/beacon의 켤지 여부만 본다). 끝나면 끄기 시각과 검증 장치를 되돌린다.

실행: CENTRAL_TEST_URL=http://127.0.0.1:8201 .venv/bin/python tests/beacon.py (기본 8200)
"""
from datetime import datetime, timedelta, timezone
import io
import json
import os
import unittest
from urllib import error, request
import uuid

from PIL import Image

from integration import BASE, ENV, Session
from local_fixtures import DeviceFixture, sql

INTERNAL = os.environ.get('CENTRAL_INTERNAL_URL', 'http://127.0.0.1:8201')


def iso(t):
    return t.isoformat(timespec='microseconds')


def jpeg():
    out = io.BytesIO()
    Image.new('RGB', (64, 48), 'gray').save(out, 'JPEG')
    return out.getvalue()


def internal(body, token=None):
    req = request.Request(INTERNAL + '/internal/ai/beacon/sync', data=json.dumps(body).encode(), method='POST',
                          headers={'Content-Type': 'application/json', 'Authorization': 'Bearer ' + (token or ENV['AI_WORKER_TOKEN'])})
    try:
        with request.urlopen(req, timeout=10) as response:
            return response.status, json.loads(response.read())
    except error.HTTPError as exc:
        return exc.code, None


class Beacon(unittest.TestCase):
    def setUp(self):
        self.saved = sql("SELECT coalesce(silenced_at::text,''),coalesce(silenced_by,'') FROM beacon_state WHERE id=1").strip().split('|')
        self.addCleanup(self.restore)
        self.fixture = DeviceFixture()
        self.addCleanup(self.cleanup)
        self.headers = {'Authorization': 'Bearer ' + self.fixture.token}
        self.iot = Session()
        self.assertEqual(self.iot.call('POST', '/iot/register', {'deviceId': self.fixture.id, 'name': '경광등 검증'}, self.headers)[0], 200)
        self.heartbeat('RUNNING')
        self.admin = Session()
        self.assertEqual(self.admin.login()[0], 200)

    def restore(self):
        at, by = self.saved
        sql("UPDATE beacon_state SET silenced_at=" + (f"'{at}'" if at else 'NULL') + ",silenced_by=" + (f"'{by}'" if by else 'NULL') + " WHERE id=1")

    def cleanup(self):
        sql(f"DELETE FROM detection_batches WHERE device_id='{self.fixture.id}'")
        self.fixture.cleanup()

    def heartbeat(self, status, states=None, expect=200, light=None):
        body = {'deviceId': self.fixture.id, 'modelName': 'verify', 'runtimeStatus': status}
        if states is not None:
            body['intrusionStates'] = [{'cameraId': c, 'zoneId': 'zone-' + c, 'state': st} for c, st in states]
        if light is not None:
            body['signalLight'] = light
        code, _ = self.iot.call('POST', '/iot/heartbeat', body, self.headers)
        self.assertEqual(code, expect)

    def event(self, type_, camera='usb-0', at=None, count=1):
        eid = str(uuid.uuid4())
        body = {'eventId': eid, 'deviceId': self.fixture.id, 'cameraId': camera, 'zoneId': 'zone-' + camera, 'type': type_,
                'occurredAt': iso(at or datetime.now(timezone.utc)), 'objectCount': count}
        self.assertEqual(self.iot.call('POST', '/iot/events', body, self.headers)[0], 200)
        return eid

    def causes(self):
        code, view = self.admin.call('GET', '/beacon')
        self.assertEqual(code, 200)
        mine = [c['eventId'] for c in view['causes'] if c['deviceId'] == self.fixture.id]
        return mine

    def listed(self, include_test=False):
        code, page = self.admin.call('GET', f'/intrusions?deviceId={self.fixture.id}&includeTest={str(include_test).lower()}')
        self.assertEqual(code, 200)
        return page

    def test_on_off_rules(self):
        self.assertEqual(self.causes(), [])
        start = self.event('INTRUSION_START', count=2)
        self.assertEqual(self.causes(), [start])
        item = self.listed()['items'][0]
        self.assertEqual((item['eventId'], item['status'], item['endedAt'], item['objectCount'], item['test']), (start, 'ACTIVE', None, 2, False))
        self.event('INTRUSION_END')
        self.assertEqual(self.causes(), [])
        item = self.listed()['items'][0]
        self.assertEqual(item['status'], 'ENDED')
        self.assertIsNotNone(item['endedAt'])

        # 테스트 영상 카메라는 켜지 않고 목록에서도 기본 제외
        test = self.event('INTRUSION_START', camera='test-video-0')
        # 경광등 제외 카메라는 .env BEACON_EXCLUDE_CAMERAS(기본 test-video*). 빈 값이면 테스트 영상도 켠다.
        excluded = 'test-video' in ENV.get('BEACON_EXCLUDE_CAMERAS', 'test-video*')
        self.assertEqual(self.causes(), [] if excluded else [test])
        self.event('INTRUSION_END', camera='test-video-0')
        self.assertEqual(self.listed()['total'], 1)
        page = self.listed(True)
        self.assertEqual((page['total'], page['items'][0]['eventId'], page['items'][0]['test'], page['items'][0]['status']), (2, test, True, 'ENDED'))

        # 장치 상태: RUNNING 아님·오프라인이면 끈다
        again = self.event('INTRUSION_START')
        self.assertEqual(self.causes(), [again])
        self.heartbeat('STOPPED')
        self.assertEqual(self.causes(), [])
        self.heartbeat('RUNNING')
        sql(f"UPDATE devices SET last_seen_at=now()-interval '31 seconds' WHERE device_id='{self.fixture.id}'")
        self.assertEqual(self.causes(), [])
        self.heartbeat('RUNNING')
        self.assertEqual(self.causes(), [again])

        # 최대 유지 시간(기본 300초)이 지나면 END가 없어도 끄고, 목록은 종료 기록 없음
        sql(f"UPDATE events SET received_at=now()-interval '301 seconds' WHERE event_id='{again}'")
        self.assertEqual(self.causes(), [])
        self.assertEqual(self.listed()['items'][0]['status'], 'NO_END')

        # 다음 START가 오면 앞 START는 종료 기록 없음으로 남는다
        newer = self.event('INTRUSION_START')
        items = {i['eventId']: i['status'] for i in self.listed()['items']}
        self.assertEqual((items[again], items[newer]), ('NO_END', 'ACTIVE'))

    def test_intrusion_states(self):
        # 현재 상태 INTRUSION이면 START 전이라도 켠다(eventId 없음)
        self.heartbeat('RUNNING', [('usb-0', 'INTRUSION')])
        self.assertEqual(self.causes(), [None])
        start = self.event('INTRUSION_START')
        self.assertEqual(self.causes(), [start])
        self.assertEqual(self.listed()['items'][0]['status'], 'ACTIVE')
        # CLEAR면 END가 없어도 끄고, 목록은 종료 기록 없음
        self.heartbeat('RUNNING', [('usb-0', 'CLEAR')])
        self.assertEqual(self.causes(), [])
        self.assertEqual(self.listed()['items'][0]['status'], 'NO_END')
        # UNKNOWN이면 빨강 아님(초록은 다른 시험 장치·장치 상태에 따라 달라진다)
        self.heartbeat('RUNNING', [('usb-0', 'UNKNOWN')])
        view = self.admin.call('GET', '/beacon')[1]
        self.assertEqual((self.causes(), view['unknown']), ([], True))
        # 빈 목록 = 판정하는 카메라 없음, 상태 행은 지운다
        self.heartbeat('RUNNING', [('usb-0', 'INTRUSION')])
        self.assertEqual(self.causes(), [start])
        self.heartbeat('RUNNING', [])
        self.assertEqual(self.causes(), [])
        self.assertEqual(sql(f"SELECT count(*) FROM intrusion_states WHERE device_id='{self.fixture.id}'").strip(), '0')
        # 최대 유지 시간이 지난 START도 현재 상태가 INTRUSION이면 켠다
        sql(f"UPDATE events SET received_at=now()-interval '301 seconds' WHERE event_id='{start}'")
        self.heartbeat('RUNNING', [('usb-0', 'INTRUSION')])
        self.assertEqual(self.causes(), [None])
        # 나중에 받은 신호가 이긴다: CLEAR 보고 뒤의 START는 바로 켜고, INTRUSION 보고 뒤의 END는 바로 끈다
        self.heartbeat('RUNNING', [('usb-0', 'CLEAR')])
        self.assertEqual(self.causes(), [])
        newer = self.event('INTRUSION_START')
        self.assertEqual(self.causes(), [newer])
        self.heartbeat('RUNNING', [('usb-0', 'INTRUSION')])
        self.event('INTRUSION_END')
        self.assertEqual(self.causes(), [])
        # 검증: 잘못된 상태, 17개 초과
        self.heartbeat('RUNNING', [('usb-0', 'MAYBE')], expect=400)
        self.heartbeat('RUNNING', [(f'cam-{i}', 'CLEAR') for i in range(17)], expect=400)

    def test_silence(self):
        first = self.event('INTRUSION_START')
        self.assertEqual(self.causes(), [first])
        self.assertEqual(self.admin.call('POST', '/beacon/silence')[0], 403)  # CSRF 없음
        self.assertEqual(Session().call('GET', '/beacon')[0], 401)
        code, view = self.admin.call('POST', '/beacon/silence', None, self.admin.csrf())
        self.assertEqual(code, 200)
        self.assertIsNotNone(view['silencedAt'])
        self.assertEqual(self.causes(), [])
        # 끈 뒤 들어온 새 침입은 다시 켠다
        sql(f"UPDATE events SET received_at=received_at-interval '1 second' WHERE event_id='{first}'")
        second = self.event('INTRUSION_START')
        self.assertEqual(self.causes(), [second])

    def test_pause(self):
        sql("UPDATE beacon_state SET paused_until=NULL,paused_by=NULL WHERE id=1")
        self.addCleanup(lambda: sql("UPDATE beacon_state SET paused_until=NULL,paused_by=NULL WHERE id=1"))
        event = self.event('INTRUSION_START')
        self.assertEqual(self.admin.call('POST', '/beacon/pause', {'minutes': 5})[0], 403)  # CSRF 없음
        self.assertEqual(self.admin.call('POST', '/beacon/pause', {'minutes': 0}, self.admin.csrf())[0], 400)
        code, view = self.admin.call('POST', '/beacon/pause', {'minutes': 5}, self.admin.csrf())
        self.assertEqual(code, 200)
        self.assertTrue(view['paused'])
        self.assertIsNotNone(view['pausedUntil'])
        # 원인은 보여 주되 세 색 모두 끈다
        self.assertIn(event, [c['eventId'] for c in view['causes']])
        self.assertEqual((view['on'], view['yellow'], view['green']), (False, False, False))
        code, desired = internal({'state': 'OFF', 'yellow': 'OFF', 'green': 'OFF', 'connected': True, 'enabled': True})
        self.assertEqual((desired['on'], desired['yellow'], desired['green'], desired['paused']), (False, False, False, True))
        # 시각이 지나면 자동으로 원래 규칙
        sql("UPDATE beacon_state SET paused_until=now()-interval '1 second' WHERE id=1")
        view = self.admin.call('GET', '/beacon')[1]
        self.assertFalse(view['paused'])
        self.assertTrue(view['on'])
        # 해제
        self.admin.call('POST', '/beacon/pause', {'minutes': 10}, self.admin.csrf())
        code, view = self.admin.call('POST', '/beacon/resume', None, self.admin.csrf())
        self.assertEqual((code, view['paused'], view['on']), (200, False, True))

    def test_thumbnail(self):
        at = datetime.now(timezone.utc) - timedelta(seconds=5)
        start = self.event('INTRUSION_START', at=at)
        self.assertFalse(self.listed()['items'][0]['hasThumbnail'])
        self.assertEqual(self.admin.call('GET', f'/intrusions/{start}/thumbnail')[0], 404)
        batch, shot = str(uuid.uuid4()), at + timedelta(milliseconds=300)
        body = {'batchId': batch, 'deviceId': self.fixture.id, 'cameraId': 'usb-0', 'sessionId': str(uuid.uuid4()),
                'startedAt': iso(shot), 'endedAt': iso(shot + timedelta(milliseconds=1)), 'model': 'verify', 'tracker': 'bytetrack',
                'cuts': [], 'frames': [{'at': iso(shot), 'objects': [{'cls': 'person', 'score': 0.9, 'box': [0.2, 0.2, 0.5, 0.9], 'trackId': 't1'}]}]}
        self.assertEqual(self.iot.call('POST', '/iot/detections', body, self.headers)[0], 200)
        boundary = 'b' + uuid.uuid4().hex
        fields = {'batchId': batch, 'deviceId': self.fixture.id, 'at': iso(shot)}
        data = b''.join(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode() for k, v in fields.items())
        data += f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="f.jpg"\r\nContent-Type: image/jpeg\r\n\r\n'.encode()
        data += jpeg() + f'\r\n--{boundary}--\r\n'.encode()
        req = request.Request(BASE + '/api/iot/detection-snapshots', data=data, method='POST',
                              headers={**self.headers, 'Content-Type': 'multipart/form-data; boundary=' + boundary})
        with request.urlopen(req, timeout=10) as response:
            self.assertEqual(response.status, 200)
        self.assertTrue(self.listed()['items'][0]['hasThumbnail'])
        req = request.Request(BASE + f'/api/intrusions/{start}/thumbnail')
        opener = self.admin.opener
        with opener.open(req, timeout=10) as response:
            self.assertEqual((response.status, response.headers['Content-Type']), (200, 'image/jpeg'))
            self.assertEqual(response.read()[:2], b'\xff\xd8')
        self.assertEqual(self.admin.call('GET', f'/intrusions/{uuid.uuid4()}/thumbnail')[0], 404)
        self.assertEqual(self.admin.call('GET', '/intrusions?size=61')[0], 400)

    def view(self):
        code, view = self.admin.call('GET', '/beacon')
        self.assertEqual(code, 200)
        return view

    def mine(self, view):
        return [g for g in view['signals'] if g['deviceId'] == self.fixture.id]

    @staticmethod
    def lidar(stage, color, node='2', state=None):
        return {'type': 'LIDAR', 'id': node, 'state': state or {0: 'NONE', 1: 'DANGER', 2: 'CAUTION', 3: 'SAFE'}[stage],
                'color': color, 'stage': stage, 'directionDeg': 135, 'distanceMm': {0: None, 1: 420, 2: 900, 3: 1800}[stage]}

    def test_signal_light(self):
        cam = {'type': 'INTRUSION', 'id': 'usb-0', 'state': 'CLEAR', 'color': 'GREEN'}
        self.heartbeat('RUNNING', light={'color': 'YELLOW', 'workersOnly': False, 'sources': [cam, self.lidar(1, 'YELLOW')]})
        view = self.view()
        # 전역 색은 실제 장치(Jetson) 상태에 따라 빨강일 수도 있어 초록이 아님만 본다
        self.assertTrue(view['on'] or view['yellow'])
        self.assertFalse(view['green'])
        # yellowReason은 전체 장치 중 첫 노랑이라, 실제 장치가 노랑이면(라이다 판정 불가 등) 이 장치 원인을 볼 수 없다
        if not [g for g in view['signals'] if g['deviceId'] != self.fixture.id and g['color'] == 'YELLOW']:
            self.assertIn('라이다 2 stage 1 0.42m', view['yellowReason'])
        [mine] = self.mine(view)
        self.assertEqual((mine['color'], mine['sources'][1]['stage'], mine['silenced']), ('YELLOW', 1, False))
        since = mine['since']
        self.heartbeat('RUNNING', light={'color': 'YELLOW', 'sources': [cam, self.lidar(2, 'YELLOW')]})
        self.assertEqual(self.mine(self.view())[0]['since'], since)  # 같은 색이면 since 유지

        # stage 3·감지 없음은 초록, 카메라 감시가 멈춰도(STOPPED) 장치 색을 보내면 감시 중으로 센다
        self.heartbeat('STOPPED', light={'color': 'GREEN', 'sources': [cam, self.lidar(3, 'GREEN')]})
        view = self.view()
        self.assertEqual(self.mine(view)[0]['color'], 'GREEN')
        self.assertGreaterEqual(view['watching'], 1)

        # 빨강: 이벤트 없이 장치 색만으로도 켜고, 원인은 카메라(eventId 없음)
        red = {'color': 'RED', 'sources': [{**cam, 'state': 'INTRUSION', 'color': 'RED'}, self.lidar(1, 'YELLOW')]}
        self.heartbeat('RUNNING', light=red)
        view = self.view()
        self.assertEqual((view['on'], view['yellow'], view['green']), (True, False, False))
        self.assertIn((None, 'usb-0'), [(c['eventId'], c['cameraId']) for c in view['causes'] if c['deviceId'] == self.fixture.id])
        # 제외 카메라 침입에서만 온 빨강은 나머지 소스 색으로 낮춘다
        excluding = 'test-video' in ENV.get('BEACON_EXCLUDE_CAMERAS', 'test-video*')
        if excluding:
            self.heartbeat('RUNNING', light={'color': 'RED', 'sources': [
                {'type': 'INTRUSION', 'id': 'test-video-0', 'state': 'INTRUSION', 'color': 'RED'}, self.lidar(2, 'YELLOW')]})
            self.assertEqual([g['color'] for g in self.mine(self.view())], ['YELLOW'])

        # 영역 안 쓰러짐: IoT는 쓰러짐 소스 없이 색 RED·reason FALL_IN_ZONE만 보낸다(2026-11-10). 원인은 FALL이고 낮추지 않는다.
        fall = {'color': 'RED', 'reason': 'FALL_IN_ZONE', 'sources': [cam, self.lidar(3, 'GREEN')]}
        self.heartbeat('RUNNING', light=fall)
        view = self.view()
        self.assertEqual((view['on'], view['yellow'], view['green']), (True, False, False))
        self.assertEqual([(g['color'], g['reason']) for g in self.mine(view)], [('RED', 'FALL_IN_ZONE')])
        mine = [c for c in view['causes'] if c['deviceId'] == self.fixture.id]
        self.assertEqual([(c['kind'], c['eventId'], c['cameraId']) for c in mine], [('FALL', None, '')])
        if excluding:
            self.heartbeat('RUNNING', light={**fall, 'sources': [
                {'type': 'INTRUSION', 'id': 'test-video-0', 'state': 'INTRUSION', 'color': 'RED'}]})
            self.assertEqual([g['color'] for g in self.mine(self.view())], ['RED'])

        # 관리자 끄기 뒤 같은 RED가 이어지는 중 침입 → FALL_IN_ZONE으로 reason이 바뀌면 since가 갱신되어 다시 빨강이 켜진다
        self.heartbeat('RUNNING', light=red)
        self.assertEqual(self.admin.call('POST', '/beacon/silence', None, self.admin.csrf())[0], 200)
        view = self.view()
        self.assertTrue(self.mine(view)[0]['silenced'])
        self.assertEqual([c for c in view['causes'] if c['deviceId'] == self.fixture.id], [])
        self.heartbeat('RUNNING', light=fall)
        view = self.view()
        self.assertFalse(self.mine(view)[0]['silenced'])
        self.assertEqual((view['on'], view['green']), (True, False))
        mine = [c for c in view['causes'] if c['deviceId'] == self.fixture.id]
        self.assertEqual([(c['kind'], c['cameraId']) for c in mine], [('FALL', '')])

        # 빈 reason은 null로 정규화되어 400이 나지 않고, null ↔ "" 전환 시 since도 유지된다
        self.heartbeat('RUNNING', light={'color': 'GREEN', 'reason': '', 'sources': []})
        mine_sig = self.mine(self.view())[0]
        self.assertIsNone(mine_sig['reason'])
        green_since = mine_sig['since']
        self.heartbeat('RUNNING', light={'color': 'GREEN', 'sources': []})
        self.assertEqual(self.mine(self.view())[0]['since'], green_since)

        # 향후 IoT가 sources에 FALL 타입을 함께 보내도 거부하지 않고 FALL 원인(카메라 포함)으로 처리한다
        self.heartbeat('RUNNING', light={'color': 'RED', 'reason': 'FALL_IN_ZONE', 'sources': [
            {'type': 'FALL', 'id': 'usb-0', 'state': 'FALL', 'color': 'RED'}]})
        mine = [c for c in self.view()['causes'] if c['deviceId'] == self.fixture.id]
        self.assertEqual([(c['kind'], c['cameraId']) for c in mine], [('FALL', 'usb-0')])

        # 관리자 끄기: 지금 노랑은 끄고(기본 초록), 색이 바뀌었다 다시 노랑이 되면 다시 켠다
        self.heartbeat('RUNNING', light={'color': 'YELLOW', 'reason': 'NO_SOURCE', 'sources': []})
        self.assertEqual(self.admin.call('POST', '/beacon/silence', None, self.admin.csrf())[0], 200)
        view = self.view()
        self.assertEqual((view['yellow'], self.mine(view)[0]['silenced']), (False, True))
        self.assertEqual(view['green'], not view['on'])
        self.heartbeat('RUNNING', light={'color': 'GREEN', 'sources': []})
        self.heartbeat('RUNNING', light={'color': 'YELLOW', 'reason': 'NO_SOURCE', 'sources': []})
        view = self.view()
        self.assertTrue(view['yellow'] or view['on'])
        self.assertFalse(self.mine(view)[0]['silenced'])
        if not [g for g in view['signals'] if g['deviceId'] != self.fixture.id and g['color'] == 'YELLOW']:
            self.assertIn('NO_SOURCE', view['yellowReason'])

        # 30초 넘게 보고가 없으면 장치 색을 쓰지 않는다
        sql(f"UPDATE device_signal_lights SET reported_at=now()-interval '60 seconds' WHERE device_id='{self.fixture.id}'")
        self.assertEqual(self.mine(self.view()), [])

        # 입력 검증
        for bad in ({'color': 'BLUE'}, {'color': 'GREEN', 'sources': [self.lidar(1, 'YELLOW') | {'stage': 5}]},
                    {'color': 'GREEN', 'sources': [{'type': 'RADAR', 'id': '1', 'state': 'NONE', 'color': 'GREEN'}]},
                    {'color': 'GREEN', 'reason': 'no source'}):
            self.heartbeat('RUNNING', light=bad, expect=400)

    def test_unknown_camera_is_not_yellow(self):
        """IoT가 카메라를 자주 바꿔 잠깐씩 UNKNOWN이 되므로 판정 불가 카메라로는 노랑을 켜지 않는다."""
        self.heartbeat('RUNNING', states=[('usb-0', 'UNKNOWN')])
        view = self.view()
        self.assertTrue(view['unknown'])
        self.assertNotIn('판정 불가 카메라 usb-0', view['yellowReason'] or '')  # 실제 장치 노랑과 섞이지 않게 원인만 본다
        # signalLight에서도 판정 불가 카메라 소스만으로 온 노랑은 장치 색에서 뺀다
        cam = {'type': 'INTRUSION', 'id': 'usb-1', 'state': 'UNKNOWN', 'color': 'YELLOW'}
        self.heartbeat('RUNNING', light={'color': 'YELLOW', 'sources': [cam, self.lidar(3, 'GREEN')]})
        view = self.view()
        self.assertEqual([(g['color'], g['reported']) for g in self.mine(view)], [('GREEN', 'YELLOW')])
        # 라이다 노랑이 함께 있으면 노랑을 유지한다
        self.heartbeat('RUNNING', light={'color': 'YELLOW', 'sources': [cam, self.lidar(1, 'YELLOW')]})
        self.assertEqual([g['color'] for g in self.mine(self.view())], ['YELLOW'])
        # 라이다 판정 불가(스마트콘 미연결)만으로 온 노랑도 초록(2026-12-16)
        dead = {'type': 'LIDAR', 'id': '4', 'state': 'UNKNOWN', 'color': 'YELLOW'}
        self.heartbeat('RUNNING', light={'color': 'YELLOW', 'sources': [dead, cam, self.lidar(2, 'GREEN')]})
        self.assertEqual([g['color'] for g in self.mine(self.view())], ['GREEN'])

    def test_worker_sync(self):
        report = {'state': 'OFF', 'connected': True, 'enabled': True, 'port': '/dev/verify'}
        self.assertEqual(internal(report, 'x' * 40)[0], 401)
        self.assertEqual(internal({**report, 'state': 'MAYBE'})[0], 400)
        before = int(sql("SELECT count(*) FROM beacon_log WHERE color='RED'"))
        last = int(sql('SELECT coalesce(max(id),0) FROM beacon_log'))
        code, desired = internal(report)
        self.assertEqual(code, 200)
        self.assertIn('on', desired)
        internal(report)
        start = self.event('INTRUSION_START')
        code, desired = internal(report)
        self.assertEqual(desired['on'], True)
        self.assertIn(start, [c['eventId'] for c in desired['causes']])
        internal({**report, 'state': 'ON'})
        internal({**report, 'state': 'ON'})
        code, view = self.admin.call('GET', '/beacon')
        self.assertEqual((view['green'], view['greenState']), (False, 'UNKNOWN'))  # 열린 침입이 있으면 초록 아님, green 생략은 UNKNOWN
        self.assertGreaterEqual(view['watching'], 1)
        internal({**report, 'state': 'ON', 'green': 'OFF'})
        internal({**report, 'state': 'ON', 'green': 'ON'})
        self.assertEqual(self.admin.call('GET', '/beacon')[1]['greenState'], 'ON')
        greens = sql(f"SELECT state FROM beacon_log WHERE id>{last} AND color='GREEN' ORDER BY id").split()
        self.assertEqual(greens, ['OFF', 'ON'])
        self.assertEqual(internal({**report, 'green': 'BLUE'})[0], 400)
        internal({**report, 'state': 'ON', 'yellow': 'OFF'})
        internal({**report, 'state': 'ON', 'yellow': 'ON'})
        self.assertEqual(self.view()['yellowState'], 'ON')
        yellows = sql(f"SELECT state FROM beacon_log WHERE id>{last} AND color='YELLOW' ORDER BY id").split()
        self.assertEqual(yellows, ['OFF', 'ON'])
        self.assertEqual(internal({**report, 'yellow': 'AMBER'})[0], 400)
        rows = sql(f"SELECT state,coalesce(event_id::text,'') FROM beacon_log WHERE color='RED' ORDER BY id DESC LIMIT 2").split()
        logged = int(sql("SELECT count(*) FROM beacon_log WHERE color='RED'")) - before
        self.assertLessEqual(logged, 2)  # 처음 OFF(이전 상태가 달랐다면 1건) + ON 1건, 반복 보고는 기록하지 않는다
        self.assertEqual(rows[0].split('|')[0], 'ON')
        self.assertEqual(self.admin.call('GET', '/beacon')[1]['state'], 'ON')
        internal(report)
        sql(f'DELETE FROM beacon_log WHERE id>{last}')  # 가짜 보고 기록은 남기지 않는다


if __name__ == '__main__':
    unittest.main(verbosity=2)
