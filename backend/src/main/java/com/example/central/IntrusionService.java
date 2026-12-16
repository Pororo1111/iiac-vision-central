package com.example.central;

import com.example.central.IntrusionMapper.*;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Duration;
import java.time.OffsetDateTime;
import java.util.*;
import java.util.regex.Pattern;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;
import tools.jackson.databind.ObjectMapper;

/**
 * 침입 목록과 경광등(V41). 색 규칙(V44)은 {@link #desired}: 빨강 > 노랑 > 초록 중 하나만 켠다.
 *
 * <p>경광등 켜기 조건: 장치·카메라·영역마다 최근 침입 이벤트가 INTRUSION_START이고(작업자 제외 판정은 IoT가 한다), 제외 카메라(테스트
 * 영상)가 아니며, 장치가 온라인(30초 이내 수신)이고 감지 RUNNING이며, 시작을 받은 지 최대 유지 시간 이내이고, 관리자 끄기 뒤에 받은
 * 시작일 때. IoT는 영역 재탐색·결과 끊김 때 END를 보내지 않으므로 최대 유지 시간으로 끈다.
 */
@Service
public class IntrusionService {
  private static final Logger log = LoggerFactory.getLogger(IntrusionService.class);
  static final Duration ONLINE=Duration.ofSeconds(30);
  static final Duration WORKER_ALIVE=Duration.ofSeconds(10);
  final IntrusionMapper db;
  final DetectionService detections;
  final ObjectMapper json;
  final Duration maxHold;
  final List<Pattern> excludes;
  final List<Pattern> tests;
  final List<String> testLike;

  public IntrusionService(IntrusionMapper db,DetectionService detections,ObjectMapper json,
      @Value("${app.beacon.max-hold-seconds:300}") long maxHold,
      @Value("${app.beacon.exclude-cameras:test-video*}") String exclude,
      @Value("${app.intrusions.test-cameras:test-video*}") String test) {
    this.db=db;this.detections=detections;this.json=json;this.maxHold=Duration.ofSeconds(maxHold);
    this.excludes=patterns(exclude).stream().map(IntrusionService::regex).toList();
    this.tests=patterns(test).stream().map(IntrusionService::regex).toList();
    this.testLike=patterns(test).stream().map(s->s.replace("\\","\\\\").replace("%","\\%").replace("_","\\_").replace("*","%")).toList();
  }
  static List<String> patterns(String csv) { return Arrays.stream(csv.split(",")).map(String::strip).filter(s->!s.isEmpty()).toList(); }
  static Pattern regex(String glob) { return Pattern.compile(Pattern.quote(glob).replace("*","\\E.*\\Q")); }

  /** 경광등을 켜지 않을 카메라(BEACON_EXCLUDE_CAMERAS). */
  boolean excluded(String camera) { return excludes.stream().anyMatch(p->p.matcher(camera).matches()); }
  /** 목록에서 테스트 영상으로 표시·기본 제외할 카메라(경광등 제외와 따로 둔다). */
  boolean test(String camera) { return tests.stream().anyMatch(p->p.matcher(camera).matches()); }

  // ── 침입 목록 ─────────────────────────────────────────
  /** status: ENDED(종료 수신), ACTIVE(진행 중, 경광등 조건과 같음), NO_END(종료 기록 없음). */
  public record Intrusion(String eventId,String deviceId,String deviceName,String cameraId,String zoneId,
      OffsetDateTime startedAt,OffsetDateTime endedAt,OffsetDateTime receivedAt,int objectCount,String status,
      boolean hasThumbnail,boolean test) {}
  public record Page(List<Intrusion> items,long total,int page,int size) {}

  public Page intrusions(String deviceId,OffsetDateTime from,OffsetDateTime to,boolean includeTest,int page,int size) {
    var q=new Query(deviceId,from,to,includeTest?List.of():testLike,size,(long)page*size);
    Set<String> active=new HashSet<>();
    for(Open o:current(OffsetDateTime.now(),true).open()) if(o.eventId()!=null) active.add(o.eventId());
    var items=db.intrusions(q).stream().map(r->new Intrusion(r.eventId(),r.deviceId(),r.deviceName(),r.cameraId(),r.zoneId(),
        r.startedAt(),r.endedAt(),r.receivedAt(),r.objectCount(),
        r.endedAt()!=null?"ENDED":active.contains(r.eventId())?"ACTIVE":"NO_END",r.hasThumbnail(),test(r.cameraId()))).toList();
    return new Page(items,db.count(q),page,size);
  }

  public Path thumbnail(UUID id) {
    Thumb t=db.thumbnail(id.toString());
    Path file=t==null?null:detections.snapshotFile(t.batchId(),t.capturedAt());
    if(file==null || !Files.isRegularFile(file)) throw new ResponseStatusException(HttpStatus.NOT_FOUND,"THUMBNAIL_NOT_FOUND");
    return file;
  }

  // ── 경광등 ───────────────────────────────────────────
  /** 열린 침입 하나. eventId가 null이면 START 없이 heartbeat 현재 상태(INTRUSION)만으로 열린 것이다. */
  public record Open(String eventId,String deviceId,String deviceName,String cameraId,String zoneId,
      OffsetDateTime occurredAt,OffsetDateTime receivedAt,int objectCount) {}
  /** unknowns: 감시 중인 장치가 판정할 수 없다고 보고한 카메라(표시만, 노랑 아님). */
  record Current(List<Open> open,List<Reported> unknowns) {}

  static String key(String device,String camera,String zone) { return device+"\t"+camera+"\t"+zone; }

  /**
   * 열린 침입(관리자 끄기 무시 전). 장치는 온라인·RUNNING이어야 하고, 경광등용이면 제외 카메라를 뺀다.
   * heartbeat에 intrusionStates를 보내는 장치는 이벤트와 현재 상태 중 나중에 받은 신호를 따른다(heartbeat는 5초 주기라 이벤트보다
   * 늦을 수 있다): START 뒤에 받은 상태가 INTRUSION이 아니면 닫힌 것으로 보고, 마지막 이벤트(END 등) 뒤에 받은 상태가 INTRUSION이면
   * START가 없거나 최대 유지 시간이 지나도 연다. 보내지 않는 장치는 START·END·최대 유지 시간만 본다.
   */
  Current current(OffsetDateTime now,boolean withExcluded) {
    var since=now.minus(ONLINE);
    Set<String> reporting=new HashSet<>(db.reporting(since));
    Map<String,Reported> states=new LinkedHashMap<>();
    for(Reported r:db.reported(since)) states.put(key(r.deviceId(),r.cameraId(),r.zoneId()),r);
    List<Open> open=new ArrayList<>();
    Set<String> seen=new HashSet<>();
    Map<String,OffsetDateTime> lastEvent=new HashMap<>();
    for(Latest l:db.latest(now.minus(maxHold))) {
      String k=key(l.deviceId(),l.cameraId(),l.zoneId());
      lastEvent.put(k,l.receivedAt());
      if(!"INTRUSION_START".equals(l.type()) || !withExcluded && excluded(l.cameraId())) continue;
      if(l.lastSeenAt()==null || !l.lastSeenAt().isAfter(since) || !"RUNNING".equals(l.runtimeStatus())) continue;
      if(reporting.contains(l.deviceId())) {
        Reported r=states.get(k);
        // START 뒤에 받은 보고가 INTRUSION이 아니거나, START 뒤 보고에서 카메라가 빠졌으면 닫힌 것으로 본다
        boolean newer=r==null?devicesReportedAfter(l.deviceId(),l.receivedAt(),states):r.reportedAt().isAfter(l.receivedAt());
        if(newer && (r==null || !"INTRUSION".equals(r.state()))) continue;
      }
      seen.add(k);
      open.add(new Open(l.eventId(),l.deviceId(),l.deviceName(),l.cameraId(),l.zoneId(),l.occurredAt(),l.receivedAt(),l.objectCount()));
    }
    List<Reported> unknowns=new ArrayList<>();
    for(var e:states.entrySet()) {
      Reported r=e.getValue();
      if(!withExcluded && excluded(r.cameraId())) continue;
      if("UNKNOWN".equals(r.state())) unknowns.add(r);
      OffsetDateTime last=lastEvent.get(e.getKey());
      if("INTRUSION".equals(r.state()) && (last==null || r.reportedAt().isAfter(last)) && seen.add(e.getKey()))
        open.add(new Open(null,r.deviceId(),r.deviceName(),r.cameraId(),r.zoneId(),r.since(),r.since(),0));
    }
    return new Current(open,unknowns);
  }

  /** 카메라 행이 없을 때: 그 장치의 다른 카메라 보고 시각으로 START 뒤에 보고가 있었는지 본다(행이 하나도 없으면 빈 목록 보고). */
  static boolean devicesReportedAfter(String device,OffsetDateTime at,Map<String,Reported> states) {
    var times=states.values().stream().filter(r->r.deviceId().equals(device)).map(Reported::reportedAt).toList();
    return times.isEmpty() || times.stream().anyMatch(t->t.isAfter(at));
  }

  /** heartbeat intrusionStates 저장. 목록에 없는 카메라 상태는 지운다. */
  @Transactional
  public void saveStates(String deviceId,List<Models.IntrusionState> states) {
    db.touchStates(deviceId);
    Map<String,Models.IntrusionState> unique=new LinkedHashMap<>();
    for(var st:states) unique.put(st.cameraId()+"/"+st.zoneId(),st);
    for(var st:unique.values()) db.upsertState(deviceId,st.cameraId(),st.zoneId(),st.state());
    db.deleteOtherStates(deviceId,new ArrayList<>(unique.keySet()));
  }

  /**
   * 빨강 원인. kind: INTRUSION(카메라 비작업자 침입), FALL(IoT signalLight reason FALL_IN_ZONE, 영역 안 쓰러짐), LIDAR(빨강 라이다 소스,
   * cameraId에 노드 번호), DEVICE(그 밖의 장치 색 RED).
   */
  public record Cause(String kind,String eventId,String deviceId,String deviceName,String cameraId,String zoneId,
      OffsetDateTime occurredAt,int objectCount) {}
  /** 장치가 보낸 경광등 색(V44). color는 제외 카메라를 반영한 실제 적용 색, reported는 IoT가 보낸 색. */
  public record SignalView(String deviceId,String deviceName,String color,String reported,boolean workersOnly,String reason,
      List<Models.SignalSource> sources,OffsetDateTime since,OffsetDateTime reportedAt,boolean silenced) {}
  /**
   * 한 번에 한 색만 켠다(빨강 > 노랑 > 초록). on: 빨강(열린 비작업자 침입 또는 장치 색 RED, 관리자 끄기 반영). yellow: 장치 색 YELLOW
   * (라이다 stage 1·2 등, 판정 불가 카메라·라이다 소스만으로 온 노랑은 뺀다). green: 빨강·노랑이 아니면 항상(기본 색, 2026-12-01).
   * 감시 중인 장치가 없거나 관리자가 끈 원인이 남아 있을 때도 초록이다. unknown: signalLight를 보내지 않는 장치의 판정 불가 카메라(표시만).
   */
  public record Desired(boolean on,boolean yellow,boolean green,int watching,boolean unknown,List<Cause> causes,
      List<SignalView> signals,String yellowReason,boolean paused) {}

  /** 관리자 일시정지(V46) 중이면 세 색을 모두 끈다. 원인 계산은 그대로 해 화면에 보여 준다. */
  static boolean paused(OffsetDateTime now,State s) { return s.pausedUntil()!=null && s.pausedUntil().isAfter(now); }

  static int rank(String color) { return switch(color) { case "RED"->2; case "YELLOW"->1; default->0; }; }

  List<Models.SignalSource> sources(String text) {
    try { return text==null?List.of():List.of(json.readValue(text,Models.SignalSource[].class)); }
    catch(RuntimeException e) { return List.of(); }
  }

  /**
   * 중앙이 장치 색에서 빼는 카메라 소스: 제외 카메라(BEACON_EXCLUDE_CAMERAS) 침입, 판정 불가(UNKNOWN) 카메라.
   * IoT는 카메라를 자주 바꾸고 그때마다 잠깐 UNKNOWN을 보내므로 카메라 판정 불가로는 노랑을 켜지 않는다(2026-11-10).
   */
  static final String FALL_IN_ZONE="FALL_IN_ZONE";

  boolean ignored(Models.SignalSource src) {
    // 라이다 판정 불가(스마트콘 미연결)도 노랑으로 보지 않는다(2026-12-16 사용자 결정: 미연결이면 초록)
    if("LIDAR".equals(src.type())) return "UNKNOWN".equals(src.state());
    return "INTRUSION".equals(src.type()) && (excluded(src.id()) || "UNKNOWN".equals(src.state()));
  }

  /**
   * 장치 색이 뺀 소스에서만 왔으면 나머지 소스 중 가장 높은 색으로 낮춘다. 영역 안 쓰러짐(reason FALL_IN_ZONE)은 소스 항목 없이 색과
   * 이유로만 오므로(2026-11-10 IoT) 빨강을 그대로 둔다.
   */
  String effective(String color,String reason,List<Models.SignalSource> sources) {
    if("GREEN".equals(color) || "RED".equals(color) && FALL_IN_ZONE.equals(reason)) return color;
    boolean ignoredHit=false,otherHit=false;
    String rest="GREEN";
    for(var src:sources) {
      if(ignored(src)) { ignoredHit|=color.equals(src.color()); continue; }
      otherHit|=color.equals(src.color());
      if(rank(src.color())>rank(rest)) rest=src.color();
    }
    return ignoredHit && !otherHit?rest:color;
  }

  String describe(SignalView v) {
    for(var src:v.sources()) {
      if(!"YELLOW".equals(src.color()) || ignored(src)) continue;
      if("LIDAR".equals(src.type()) && src.stage()!=null && src.stage()>0)
        return "라이다 "+src.id()+" stage "+src.stage()+(src.distanceMm()==null?"":String.format(" %.2fm",src.distanceMm()/1000.0));
      return "판정 불가 "+("LIDAR".equals(src.type())?"라이다 ":"FALL".equals(src.type())?"쓰러짐 ":"카메라 ")+src.id()+"("+src.state()+")";
    }
    return v.reason()==null?"장치 "+v.deviceId()+" 노랑":"판정 불가 "+v.deviceId()+"("+v.reason()+")";
  }

  Desired desired(OffsetDateTime now,State s) {
    var since=now.minus(ONLINE);
    var silenced=s.silencedAt();
    List<SignalView> signals=new ArrayList<>();
    Set<String> signalling=new HashSet<>();
    for(Signal g:db.signals(since)) {
      var src=sources(g.sources());
      String color=effective(g.color(),g.reason(),src);
      signals.add(new SignalView(g.deviceId(),g.deviceName(),color,g.color(),g.workersOnly(),g.reason(),src,g.since(),g.reportedAt(),
          !"GREEN".equals(color) && silenced!=null && !g.since().isAfter(silenced)));
      signalling.add(g.deviceId());
    }
    var current=current(now,false);
    var open=current.open();
    List<Cause> causes=new ArrayList<>(open.stream()
        .filter(l->silenced==null || l.receivedAt().isAfter(silenced))
        .map(l->new Cause("INTRUSION",l.eventId(),l.deviceId(),l.deviceName(),l.cameraId(),l.zoneId(),l.occurredAt(),l.objectCount()))
        .toList());
    // 관리자가 끈 원인이 아직 열려 있으면 초록도 켜지 않는다
    boolean silencedOpen=causes.size()<open.size();
    for(var v:signals) {
      if(!"RED".equals(v.color()) || v.silenced()) continue;
      boolean added=false,fallAdded=false;
      for(var src:v.sources()) {
        if(!"RED".equals(src.color()) || "INTRUSION".equals(src.type()) && excluded(src.id())) continue;
        String kind=switch(src.type()) { case "LIDAR"->"LIDAR"; case "FALL"->"FALL"; default->"INTRUSION"; };
        if(causes.stream().noneMatch(c->c.deviceId().equals(v.deviceId()) && c.kind().equals(kind) && c.cameraId().equals(src.id()))) {
          var cause=new Cause(kind,null,v.deviceId(),v.deviceName(),src.id(),"",v.since(),0);
          if("FALL".equals(kind)) { causes.add(0,cause); fallAdded=true; }
          else causes.add(cause);
        }
        added=true;
      }
      // 쓰러짐은 별도 소스 없이 reason FALL_IN_ZONE만으로 올 수 있으므로 장치 단위 원인으로 앞에 둔다(관제 화면은 첫 원인을 표시)
      if(!fallAdded && FALL_IN_ZONE.equals(v.reason())) {
        causes.add(0,new Cause("FALL",null,v.deviceId(),v.deviceName(),"","",v.since(),0));
        added=true;
      }
      if(!added && causes.stream().noneMatch(c->c.deviceId().equals(v.deviceId())))
        causes.add(new Cause("DEVICE",null,v.deviceId(),v.deviceName(),"","",v.since(),0));
    }
    // 판정 불가 카메라는 노랑으로 보지 않는다(ignored 참고). unknown 표시용으로만 센다.
    var unknowns=current.unknowns().stream().filter(r->!signalling.contains(r.deviceId())).toList();
    String yellowReason=null;
    for(var v:signals) {
      if(!"YELLOW".equals(v.color())) continue;
      if(v.silenced()) { silencedOpen=true; continue; }
      if(yellowReason==null) yellowReason=v.deviceName()+" · "+describe(v);
    }
    silencedOpen|=signals.stream().anyMatch(v->"RED".equals(v.color()) && v.silenced());
    boolean on=!causes.isEmpty();
    boolean yellow=!on && yellowReason!=null;
    int watching=db.watching(since);
    boolean green=!on && !yellow;
    if(paused(now,s)) return new Desired(false,false,false,watching,!unknowns.isEmpty(),causes,signals,yellow?yellowReason:null,true);
    return new Desired(on,yellow,green,watching,!unknowns.isEmpty(),causes,signals,yellow?yellowReason:null,false);
  }

  /** heartbeat signalLight 저장(V44). 빈 reason은 null로 정규화하고 색·사유 변화 시 로그를 남긴다. */
  @Transactional
  public void saveSignal(String deviceId,Models.SignalLight light) {
    var src=light.sources()==null?List.<Models.SignalSource>of():light.sources();
    String reason=light.reason()==null || light.reason().isBlank()?null:light.reason();
    SignalPrev prev=db.upsertSignal(deviceId,light.color(),Boolean.TRUE.equals(light.workersOnly()),reason,json.writeValueAsString(src));
    if(prev==null || !light.color().equals(prev.color()) || !Objects.equals(reason,prev.reason())) {
      log.info("signalLight {} {}({}) -> {}({}) sources={}",deviceId,
          prev==null?null:prev.color(),prev==null?null:prev.reason(),light.color(),reason,src.size());
    }
  }

  /** 워커 보고. state·yellow·green: 보드에서 확인한 빨강·노랑·초록 실제 상태. reason: 워커가 끈 이유(시작·종료·연결 끊김 등, 선택). */
  public record Report(String state,String yellow,String green,boolean connected,boolean enabled,String port,String error,String reason) {}

  @Transactional
  public Desired sync(Report r) {
    var now=OffsetDateTime.now();
    Previous previous=db.report(r.state(),r.yellow(),r.green(),r.connected(),r.enabled(),cut(r.port(),200),cut(r.error(),500));
    var desired=desired(now,db.state());
    boolean custom=r.reason()!=null && !r.reason().isBlank();
    var st=db.state();
    if(!custom && desired.paused()) r=new Report(r.state(),r.yellow(),r.green(),r.connected(),r.enabled(),r.port(),r.error(),
        "일시정지("+st.pausedBy()+", "+st.pausedUntil().atZoneSameInstant(java.time.ZoneId.of("Asia/Seoul")).toLocalTime().withNano(0)+"까지)");
    custom=r.reason()!=null && !r.reason().isBlank();
    if(!r.state().equals(previous.state()) && !"UNKNOWN".equals(r.state())) {
      Cause c=desired.causes().isEmpty()?null:desired.causes().get(0);
      boolean on="ON".equals(r.state());
      String reason=custom?r.reason():on && c!=null?label(c):"침입 없음";
      db.log("RED",r.state(),cut(reason,300),on && c!=null?c.eventId():null);
    }
    if(!r.yellow().equals(previous.yellowState()) && !"UNKNOWN".equals(r.yellow())) {
      String reason=custom?r.reason():"ON".equals(r.yellow()) && desired.yellowReason()!=null?desired.yellowReason()
          :desired.on()?"빨강 우선":"주의 해제";
      db.log("YELLOW",r.yellow(),cut(reason,300),null);
    }
    if(!r.green().equals(previous.greenState()) && !"UNKNOWN".equals(r.green())) {
      String reason=custom?r.reason():"ON".equals(r.green())?(desired.watching()==0?"기본(감시 중인 장치 없음)":"정상")
          :desired.on()?"침입 중":desired.yellow()?"주의(노랑)":"꺼짐";
      db.log("GREEN",r.green(),cut(reason,300),null);
    }
    return desired;
  }

  static String label(Cause c) {
    return switch(c.kind()) {
      case "FALL"->"영역 안 쓰러짐 "+c.deviceId()+(c.cameraId().isEmpty()?"":"/"+c.cameraId());
      case "LIDAR"->"라이다 "+c.deviceId()+"/"+c.cameraId()+" 근접";
      case "DEVICE"->"장치 빨강 "+c.deviceId();
      default->"침입 "+c.deviceId()+"/"+c.cameraId()+(c.eventId()==null?"(현재 상태)":"");
    };
  }

  static String cut(String s,int n) { return s==null?null:s.length()>n?s.substring(0,n):s; }

  /** on·green은 켤지 여부, state·greenState는 워커가 확인한 실제 상태(워커 보고가 끊기면 UNKNOWN). */
  public record View(boolean on,boolean yellow,boolean green,int watching,boolean unknown,String state,String yellowState,String greenState,
      boolean connected,boolean enabled,boolean workerAlive,String port,String lastError,OffsetDateTime reportedAt,
      OffsetDateTime silencedAt,String silencedBy,List<Cause> causes,String yellowReason,List<SignalView> signals,List<Log> recent,
      long maxHoldSeconds,boolean paused,OffsetDateTime pausedUntil,String pausedBy) {}

  public View view() {
    var now=OffsetDateTime.now();
    State s=db.state();
    var d=desired(now,s);
    boolean alive=s.reportedAt()!=null && s.reportedAt().isAfter(now.minus(WORKER_ALIVE));
    return new View(d.on(),d.yellow(),d.green(),d.watching(),d.unknown(),alive?s.state():"UNKNOWN",alive?s.yellowState():"UNKNOWN",
        alive?s.greenState():"UNKNOWN",alive && s.connected(),s.enabled(),alive,s.port(),s.lastError(),s.reportedAt(),s.silencedAt(),
        s.silencedBy(),d.causes(),d.yellowReason(),d.signals(),db.logs(10),maxHold.toSeconds(),d.paused(),
        d.paused()?s.pausedUntil():null,d.paused()?s.pausedBy():null);
  }

  /** 일시정지: minutes분 동안 모두 끈다. 다시 부르면 지금부터 새로 계산한다. */
  public View pause(String admin,int minutes) {
    db.pause(OffsetDateTime.now().plusMinutes(minutes),admin);
    log.info("경광등 일시정지 {}분 ({})",minutes,admin);
    return view();
  }

  public View resume(String admin) {
    db.pause(null,null);
    log.info("경광등 일시정지 해제 ({})",admin);
    return view();
  }

  public View silence(String admin) {
    db.silence(admin);
    return view();
  }
}
