package com.example.central;

import com.example.central.PipelineModels.*;
import java.nio.file.Path;
import java.time.LocalDate;
import java.time.OffsetDateTime;
import java.time.ZoneId;
import java.time.ZonedDateTime;
import java.time.temporal.ChronoUnit;
import java.util.*;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;
import tools.jackson.databind.ObjectMapper;

/**
 * 자동 파이프라인(V39·V40). 매일 정해진 시각(기본 18:00 KST) 또는 관리자 요청 때 호스트 작업(ai-worker/auto_fp.py)이 판별 작업을
 * 가져가 지난 실행 이후의 오탐 의심 사진을 박스별 판별한다(기본 Gemma, 설정으로 Claude 헤드리스). 작업이 날짜별 보강 데이터셋·오탐 판단 기억을 만들고
 * 끝을 알리면, 중앙은 데이터셋을 등록하고 판별 사진이 기준 수 이상 쌓였을 때 로컬 보강 데이터셋 전체로 AUTO 학습을 만든다.
 * 수집 이미지(training_samples)를 베이스 모델 초안 라벨로 학습하던 이전 경로는 쓰지 않는다.
 */
@Service
public class AutoFpService {
  static final ZoneId KST=ZoneId.of("Asia/Seoul");
  /** 한 번에 판별하는 최대 사진 수. 넘으면 나머지는 다음 실행이 이어서 본다. */
  static final int LIMIT=600;
  /** scripts/ai_assets.py CLASSES와 같은 순서. 등록하는 데이터셋 클래스 표는 이 앞부분과 같아야 한다. */
  static final List<String> CLASSES=List.of("person","safety_vest","traffic_cone","hard_hat","signal_tower","smart_cone");
  final AutoFpMapper db;
  final FpCheckService checks;
  final DetectionService detections;
  final PipelineService pipelines;
  final TrainingMapper runs;
  final ObjectMapper json;

  public AutoFpService(AutoFpMapper db,FpCheckService checks,DetectionService detections,PipelineService pipelines,TrainingMapper runs,ObjectMapper json) {
    this.db=db;this.checks=checks;this.detections=detections;this.pipelines=pipelines;this.runs=runs;this.json=json;
  }
  static ResponseStatusException error(HttpStatus status,String code) { return new ResponseStatusException(status,code); }

  // ---- 관리자 ----
  public AutoStatus status() {
    var s=db.settings();
    var now=ZonedDateTime.now(KST);
    var next=now.toLocalDate().atTime(s.runAt()).atZone(KST);
    if(Objects.equals(s.lastRunDate(),now.toLocalDate()) || next.isBefore(now)) next=next.plusDays(1);
    String deployed=db.deployedModel();
    return new AutoStatus(s,s.since()==null?0:db.eligible(s.since(),OffsetDateTime.now(),null),db.untrained(),db.running(),db.recent(7),
        next.toOffsetDateTime(),db.latestAuto(),deployed,deployed==null?null:db.modelName(deployed),db.localDatasets().size());
  }
  public AutoStatus update(AutoUpdate u) {
    db.updateSettings(u.enabled(),u.runAt(),u.minSamples(),u.epochs(),u.basePolicy(),u.judge()==null?db.settings().judge():u.judge());
    return status();
  }
  /** '지금 실행': 작업이 1분 안에 가져간다. 켜짐 여부·시각과 무관하다. */
  public AutoStatus request() {
    db.expire();
    if(db.running()!=null) throw error(HttpStatus.CONFLICT,"AUTO_RUNNING");
    db.request();
    return status();
  }

  // ---- 호스트 작업 ----
  /** 실행할 때가 되었으면 실행 기록을 만들고 판별할 사진을 돌려준다. 아니면 null. deviceId는 검증 테스트용 범위 제한이다. */
  @Transactional
  public AutoJob claim(String deviceId) {
    if(deviceId!=null && !deviceId.matches("[A-Za-z0-9_-]{1,64}")) throw error(HttpStatus.BAD_REQUEST,"INVALID_REQUEST");
    var s=db.lockSettings();
    db.expire();
    if(db.running()!=null) return null;
    var now=ZonedDateTime.now(KST);
    boolean manual=s.requestedAt()!=null;
    boolean scheduled=s.enabled() && !now.toLocalTime().isBefore(s.runAt()) && !Objects.equals(s.lastRunDate(),now.toLocalDate());
    if(!manual && !scheduled) return null;
    OffsetDateTime since=s.since()==null?now.toLocalDate().atStartOfDay(KST).toOffsetDateTime():s.since();
    OffsetDateTime until=now.toOffsetDateTime().truncatedTo(ChronoUnit.MICROS);
    var found=until.isAfter(since)?db.candidates(since,until,LIMIT+1,deviceId):List.<AutoFpMapper.Candidate>of();
    if(found.size()>LIMIT) {
      until=found.get(LIMIT).capturedAt();
      final OffsetDateTime end=until;
      found=found.stream().filter(c -> c.capturedAt().isBefore(end)).toList();
    }
    String id=UUID.randomUUID().toString();
    String model=db.deployedModel();
    db.insertRun(id,manual?"MANUAL":"SCHEDULE",since,until,model,s.judge());
    db.claimed(scheduled && !manual,now.toLocalDate(),"오탐 의심 사진 "+found.size()+"장 판별 중");
    var items=new ArrayList<AutoItem>();
    for(var c:found)
      items.add(new AutoItem(c.id(),c.batchId(),c.capturedAt(),c.deviceId(),c.cameraId(),c.reviewStatus(),
          detections.snapshotFile(c.batchId(),c.capturedAt()).toString(),c.width(),c.height(),checks.objs(c.batchId(),c.capturedAt()),c.verdicts()));
    return new AutoJob(id,manual?"MANUAL":"SCHEDULE",since,until,model,s.judge(),items);
  }

  /**
   * 판별 결과를 받는다. 데이터셋을 local:로 등록하고, 판별한 사진을 관리자 확인 대기에서 빼고(AUTO), 다음 시작점을 옮긴다.
   * 지난 학습 이후 판별 사진이 기준 수 이상이면 로컬 보강 데이터셋 전체로 AUTO 학습을 만든다. 실패면 시작점을 그대로 둔다.
   */
  @Transactional
  public AutoRun finish(UUID id,AutoFinish body) {
    db.lockSettings();
    var run=db.lockRun(id.toString());
    if(run==null) throw error(HttpStatus.NOT_FOUND,"AUTO_RUN_NOT_FOUND");
    if(!run.status().equals("RUNNING")) throw error(HttpStatus.CONFLICT,"AUTO_RUN_FINISHED");
    String external=null;
    if(body.dataset()!=null) {
      if(!body.status().equals("DONE")) throw error(HttpStatus.BAD_REQUEST,"INVALID_REQUEST");
      external=register(body.dataset());
    }
    if(body.verdicts()!=null)
      for(var v:body.verdicts()) {
        if(!json.readTree(v.verdicts()).isObject()) throw error(HttpStatus.BAD_REQUEST,"INVALID_VERDICTS");
        db.judged(v.fpCheckId().toString(),v.verdicts(),id.toString(),"auto-"+(run.judge()==null?"gemma":run.judge().toLowerCase()));
      }
    db.finishRun(id.toString(),body.status(),body.photos(),body.judged(),body.excluded(),body.falseBoxes(),body.realBoxes(),
        body.memoryAdded(),external,body.message(),body.detail());
    String result=body.message();
    if(!body.status().equals("FAILED")) {
      var s=db.settings();
      int pending=db.untrained();
      if(body.status().equals("DONE") && pending>=s.minSamples() && pending>0) {
        if(db.autoQueued()>0) result+=" · 이미 대기 중인 자동 학습이 있어 새로 만들지 않음";
        else {
          String pipeline=pipelines.createAuto(base(s.basePolicy()),s.epochs(),db.localDatasets());
          result+=" · 판별 사진 "+pending+"장으로 자동 학습 시작";
          db.started(id.toString(),pipeline,result);
        }
      } else if(body.status().equals("DONE")) result+=" · 학습 대기 "+pending+"/"+s.minSamples()+"장";
    }
    db.finished(body.status().equals("FAILED")?null:run.until(),result.length()>300?result.substring(0,300):result);
    return db.lockRun(id.toString());
  }

  /** 로컬 보강 데이터셋 경로는 .artifacts/ai-assets/datasets/{name}/data.yaml 형식만 받는다. */
  String register(AutoDataset d) {
    Path yaml=Path.of(d.yamlPath()).normalize();
    if(!yaml.isAbsolute() || !yaml.endsWith(Path.of("ai-assets","datasets",d.name(),"data.yaml")) || !java.nio.file.Files.isRegularFile(yaml))
      throw error(HttpStatus.BAD_REQUEST,"INVALID_DATASET_PATH");
    if(!json.readTree(d.counts()).isObject()) throw error(HttpStatus.BAD_REQUEST,"INVALID_COUNTS");
    if(d.classes().size()>CLASSES.size() || !d.classes().equals(CLASSES.subList(0,d.classes().size()))) throw error(HttpStatus.BAD_REQUEST,"CLASS_MISMATCH");
    String url="local:"+d.name();
    if(db.externalExists(url)>0) throw error(HttpStatus.CONFLICT,"DATASET_EXISTS");
    String id=UUID.randomUUID().toString();
    var mapping=new ArrayList<Integer>();
    for(int i=0;i<d.classes().size();i++) mapping.add(i);
    db.insertExternal(id,url,d.name().substring("auto-".length()),d.name(),yaml.toString(),json.writeValueAsString(d.classes()),
        json.writeValueAsString(mapping),d.counts());
    return id;
  }

  /** DEPLOYED: 장치에 적용된 모델, LATEST: 최근 평가 통과 후보, 없으면 현장 기본 모델. */
  String base(String policy) {
    if(policy.equals("DEPLOYED")) {
      String deployed=db.deployedModel();
      if(deployed!=null && runs.released(deployed)==1) return "release:"+deployed;
    }
    if(!policy.equals("DEFAULT")) {
      String latest=runs.latestRelease();
      if(latest!=null) return "release:"+latest;
    }
    return "default";
  }
}
