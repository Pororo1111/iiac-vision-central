package com.example.central;

import java.time.OffsetDateTime;
import java.util.List;
import org.apache.ibatis.annotations.*;

/** 침입 목록(시작·종료 짝, 대표 사진)과 경광등 상태(V41). */
@Mapper
public interface IntrusionMapper {
  /** 침입 시작 뒤 같은 장치·카메라·영역의 다음 침입 이벤트. END면 종료 시각, START면(종료 기록 없음) null. */
  String NEXT = " LEFT JOIN LATERAL (SELECT n.type,n.occurred_at FROM events n"
      + " WHERE n.device_id=s.device_id AND n.camera_id=s.camera_id AND n.zone_id=s.zone_id"
      + " AND n.type IN ('INTRUSION_START','INTRUSION_END') AND n.event_id&lt;&gt;s.event_id"
      + " AND (n.occurred_at&gt;s.occurred_at OR n.occurred_at=s.occurred_at AND n.type='INTRUSION_END')"
      + " ORDER BY n.occurred_at,n.event_id LIMIT 1) nx ON true";
  /** 침입 시각 ±5초 안에서 가장 가까운 장치 원본 사진(오버레이 없음). IoT는 침입 순간 프레임 1장을 보낸다. */
  String THUMB = " LEFT JOIN LATERAL (SELECT ds.batch_id,ds.captured_at FROM detection_batches b"
      + " JOIN detection_snapshots ds ON ds.batch_id=b.batch_id"
      + " WHERE b.device_id=s.device_id AND b.camera_id=s.camera_id"
      + " AND b.started_at BETWEEN s.occurred_at-interval '60 seconds' AND s.occurred_at+interval '5 seconds'"
      + " AND ds.captured_at BETWEEN s.occurred_at-interval '5 seconds' AND s.occurred_at+interval '5 seconds'"
      + " ORDER BY abs(extract(epoch FROM ds.captured_at-s.occurred_at)),ds.batch_id LIMIT 1) th ON true";
  String FILTER = " WHERE s.type='INTRUSION_START'"
      + "<if test='deviceId != null'> AND s.device_id=#{deviceId}</if>"
      + "<if test='from != null'> AND s.occurred_at &gt;= #{from}</if>"
      + "<if test='to != null'> AND s.occurred_at &lt;= #{to}</if>"
      + "<foreach item='p' collection='excludes'> AND s.camera_id NOT LIKE #{p}</foreach>";

  record Row(String eventId,String deviceId,String deviceName,String cameraId,String zoneId,OffsetDateTime startedAt,
      OffsetDateTime receivedAt,int objectCount,OffsetDateTime endedAt,boolean hasThumbnail) {}
  record Query(String deviceId,OffsetDateTime from,OffsetDateTime to,List<String> excludes,int size,long offset) {}

  @Select("<script>SELECT s.event_id::text AS event_id,s.device_id,d.name AS device_name,s.camera_id,s.zone_id,"
      + "s.occurred_at AS started_at,s.received_at,s.object_count,"
      + "CASE WHEN nx.type='INTRUSION_END' THEN nx.occurred_at END AS ended_at,th.batch_id IS NOT NULL AS has_thumbnail"
      + " FROM events s JOIN devices d ON d.device_id=s.device_id" + NEXT + THUMB + FILTER
      + " ORDER BY s.occurred_at DESC,s.event_id DESC LIMIT #{size} OFFSET #{offset}</script>")
  List<Row> intrusions(Query q);

  @Select("<script>SELECT count(*) FROM events s" + FILTER + "</script>")
  long count(Query q);

  record Thumb(String batchId,OffsetDateTime capturedAt) {}
  @Select("<script>SELECT th.batch_id::text AS batch_id,th.captured_at FROM events s" + THUMB
      + " WHERE s.event_id=CAST(#{id} AS uuid) AND s.type='INTRUSION_START' AND th.batch_id IS NOT NULL</script>")
  Thumb thumbnail(String id);

  /** 장치·카메라·영역마다 최근(since 이후 수신) 마지막 침입 이벤트와 장치 상태. */
  record Latest(String eventId,String deviceId,String deviceName,String cameraId,String zoneId,String type,
      OffsetDateTime occurredAt,OffsetDateTime receivedAt,int objectCount,OffsetDateTime lastSeenAt,String runtimeStatus) {}
  @Select("SELECT DISTINCT ON (e.device_id,e.camera_id,e.zone_id) e.event_id::text AS event_id,e.device_id,"
      + "d.name AS device_name,e.camera_id,e.zone_id,e.type,e.occurred_at,e.received_at,e.object_count,"
      + "d.last_seen_at,d.runtime_status FROM events e JOIN devices d ON d.device_id=e.device_id"
      + " WHERE e.type IN ('INTRUSION_START','INTRUSION_END') AND e.received_at>=#{since}"
      + " ORDER BY e.device_id,e.camera_id,e.zone_id,e.occurred_at DESC,e.event_id DESC")
  List<Latest> latest(OffsetDateTime since);

  /** state는 빨강, greenState는 초록(V42), yellowState는 노랑(V44)의 실제 상태. */
  record State(String state,String yellowState,String greenState,boolean connected,boolean enabled,String port,String lastError,
      OffsetDateTime reportedAt,OffsetDateTime silencedAt,String silencedBy,OffsetDateTime pausedUntil,String pausedBy) {}
  @Select("SELECT state,yellow_state,green_state,connected,enabled,port,last_error,reported_at,silenced_at,silenced_by,paused_until,paused_by FROM beacon_state WHERE id=1")
  State state();

  /** 보고를 저장하고 이전 색별 상태를 돌려준다(변화 기록용). */
  record Previous(String state,String yellowState,String greenState) {}
  @Select("UPDATE beacon_state n SET state=#{state},yellow_state=#{yellow},green_state=#{green},connected=#{connected},enabled=#{enabled},"
      + "port=#{port},last_error=#{error},reported_at=now() FROM (SELECT state,yellow_state,green_state FROM beacon_state WHERE id=1) o"
      + " WHERE n.id=1 RETURNING o.state,o.yellow_state,o.green_state")
  Previous report(String state,String yellow,String green,boolean connected,boolean enabled,String port,String error);

  @Insert("INSERT INTO beacon_log(color,state,reason,event_id) VALUES(#{color},#{state},#{reason},CAST(#{eventId} AS uuid))")
  void log(String color,String state,String reason,String eventId);

  record Log(OffsetDateTime at,String color,String state,String reason,String eventId) {}
  @Select("SELECT at,color,state,reason,event_id::text AS event_id FROM beacon_log ORDER BY at DESC,id DESC LIMIT #{limit}")
  List<Log> logs(int limit);

  /** 감시 중인 장치 수: 온라인이고 RUNNING이거나 경광등 색(signalLight)을 보내는 장치. 0이면 확인 불가라 모두 끈다. */
  @Select("SELECT count(*) FROM devices d WHERE d.last_seen_at>#{since} AND (d.runtime_status='RUNNING'"
      + " OR EXISTS (SELECT 1 FROM device_signal_lights l WHERE l.device_id=d.device_id AND l.reported_at>#{since}))")
  int watching(OffsetDateTime since);

  @Update("UPDATE beacon_state SET silenced_at=now(),silenced_by=#{admin} WHERE id=1")
  void silence(String admin);

  /** 일시정지(V46). until이 null이면 해제. */
  @Update("UPDATE beacon_state SET paused_until=#{until},paused_by=#{admin} WHERE id=1")
  void pause(OffsetDateTime until,String admin);

  // ── heartbeat 카메라별 현재 침입 상태(V43) ─────────────────
  @Update("UPDATE devices SET intrusion_states_at=now() WHERE device_id=#{deviceId}")
  void touchStates(String deviceId);

  /** 같은 상태가 이어지면 since를 유지한다. */
  @Insert("INSERT INTO intrusion_states(device_id,camera_id,zone_id,state,since,reported_at)"
      + " VALUES(#{deviceId},#{cameraId},#{zoneId},#{state},now(),now())"
      + " ON CONFLICT(device_id,camera_id,zone_id) DO UPDATE SET reported_at=now(),"
      + " since=CASE WHEN intrusion_states.state=excluded.state THEN intrusion_states.since ELSE now() END,state=excluded.state")
  void upsertState(String deviceId,String cameraId,String zoneId,String state);

  /** 이번 보고에 없는 카메라 상태는 지운다(판정 안 함). keys는 camera_id||'/'||zone_id. */
  @Delete("<script>DELETE FROM intrusion_states WHERE device_id=#{deviceId}"
      + "<if test='keys.size() &gt; 0'> AND camera_id||'/'||zone_id NOT IN"
      + "<foreach item='k' collection='keys' open='(' separator=',' close=')'>#{k}</foreach></if></script>")
  void deleteOtherStates(String deviceId,List<String> keys);

  /** 상태를 보내는 장치(최근 heartbeat에 필드가 있었음) 중 감시 중(온라인·RUNNING)인 장치. */
  @Select("SELECT device_id FROM devices WHERE intrusion_states_at>#{since} AND last_seen_at>#{since} AND runtime_status='RUNNING'")
  List<String> reporting(OffsetDateTime since);

  record Reported(String deviceId,String deviceName,String cameraId,String zoneId,String state,OffsetDateTime since,
      OffsetDateTime reportedAt) {}
  @Select("SELECT s.device_id,d.name AS device_name,s.camera_id,s.zone_id,s.state,s.since,s.reported_at FROM intrusion_states s"
      + " JOIN devices d ON d.device_id=s.device_id WHERE d.intrusion_states_at>#{since} AND d.last_seen_at>#{since}"
      + " AND d.runtime_status='RUNNING'")
  List<Reported> reported(OffsetDateTime since);

  // ── heartbeat 관제실 경광등 색(V44) ─────────────────────
  /** 같은 색·사유가 이어지면 since를 유지하고, 색이나 사유가 바뀌면 since를 갱신한다. 변경 전 색·사유를 돌려준다. */
  record SignalPrev(String color,String reason) {}
  @Select("WITH prev AS (SELECT color,reason FROM device_signal_lights WHERE device_id=#{deviceId}),"
      + " up AS (INSERT INTO device_signal_lights(device_id,color,workers_only,reason,sources,since,reported_at)"
      + " VALUES(#{deviceId},#{color},#{workersOnly},#{reason},CAST(#{sources} AS jsonb),now(),now())"
      + " ON CONFLICT(device_id) DO UPDATE SET reported_at=now(),workers_only=excluded.workers_only,reason=excluded.reason,"
      + " sources=excluded.sources,"
      + " since=CASE WHEN device_signal_lights.color=excluded.color"
      + " AND device_signal_lights.reason IS NOT DISTINCT FROM excluded.reason"
      + " THEN device_signal_lights.since ELSE now() END,"
      + " color=excluded.color RETURNING device_id)"
      + " SELECT p.color,p.reason FROM up LEFT JOIN prev p ON true")
  SignalPrev upsertSignal(String deviceId,String color,boolean workersOnly,String reason,String sources);

  /** 온라인 장치의 30초 이내 보고(RUNNING은 묻지 않는다: 카메라 감시가 멈춰도 라이다는 판정할 수 있고, IoT가 판정 불가를 노랑으로 보낸다). */
  record Signal(String deviceId,String deviceName,String color,boolean workersOnly,String reason,String sources,
      OffsetDateTime since,OffsetDateTime reportedAt) {}
  @Select("SELECT l.device_id,d.name AS device_name,l.color,l.workers_only,l.reason,l.sources::text AS sources,l.since,l.reported_at"
      + " FROM device_signal_lights l JOIN devices d ON d.device_id=l.device_id"
      + " WHERE l.reported_at>#{since} AND d.last_seen_at>#{since} ORDER BY l.device_id")
  List<Signal> signals(OffsetDateTime since);
}
