package com.example.central;

import com.example.central.PipelineModels.AutoRun;
import com.example.central.PipelineModels.AutoSettings;
import java.time.LocalDate;
import java.time.OffsetDateTime;
import java.util.List;
import org.apache.ibatis.annotations.*;

/** 자동 파이프라인(V39): 설정, 하루 실행 기록, 판별 대상 오탐 의심 사진, 로컬 보강 데이터셋 등록. */
@Mapper
public interface AutoFpMapper {
  String SETTINGS="SELECT enabled,run_at,min_samples,epochs,base_policy,last_run_date,last_result,updated_at,since,requested_at,judge FROM auto_pipeline_settings WHERE id=1";
  @Select(SETTINGS) AutoSettings settings();
  @Select(SETTINGS+" FOR UPDATE") AutoSettings lockSettings();
  @Update("UPDATE auto_pipeline_settings SET enabled=#{enabled},run_at=#{runAt}::time,min_samples=#{minSamples},epochs=#{epochs},base_policy=#{basePolicy},judge=#{judge},updated_at=now() WHERE id=1")
  void updateSettings(boolean enabled,String runAt,int minSamples,int epochs,String basePolicy,String judge);
  @Update("UPDATE auto_pipeline_settings SET requested_at=now() WHERE id=1") void request();
  /** 예약 실행은 오늘 실행한 것으로 기록하고, 관리자 요청은 비운다. */
  @Update("UPDATE auto_pipeline_settings SET last_run_date=CASE WHEN #{scheduled} THEN #{today} ELSE last_run_date END,requested_at=NULL,last_result=#{result} WHERE id=1")
  void claimed(boolean scheduled,LocalDate today,String result);
  /** 판별을 마친 실행만 다음 시작점을 옮긴다. 실패하면 같은 구간을 다음 실행이 다시 본다. */
  @Update("UPDATE auto_pipeline_settings SET since=coalesce(#{since},since),last_result=#{result} WHERE id=1")
  void finished(OffsetDateTime since,String result);

  String RUN="id::text,status,trigger_kind,since,until,model_id::text,photos,judged,excluded,false_boxes,real_boxes,memory_added,external_id::text,pipeline_id::text,message,started_at,finished_at,judge";
  @Select("SELECT "+RUN+" FROM auto_fp_runs WHERE status='RUNNING'") AutoRun running();
  @Select("SELECT "+RUN+" FROM auto_fp_runs WHERE id=#{id}::uuid FOR UPDATE") AutoRun lockRun(String id);
  @Select("SELECT "+RUN+" FROM auto_fp_runs ORDER BY started_at DESC,id LIMIT #{limit}") List<AutoRun> recent(int limit);
  /** 작업이 6시간 넘게 끝을 알리지 않으면(프로세스 중단 등) 실패로 두고 다음 실행을 막지 않는다. */
  @Update("UPDATE auto_fp_runs SET status='FAILED',message='작업이 6시간 안에 끝을 알리지 않았습니다.',finished_at=now() WHERE status='RUNNING' AND started_at<now()-interval '6 hours'")
  int expire();
  @Insert("INSERT INTO auto_fp_runs(id,trigger_kind,since,until,model_id,judge) VALUES(#{id}::uuid,#{trigger},#{since},#{until},#{model}::uuid,#{judge})")
  void insertRun(String id,String trigger,OffsetDateTime since,OffsetDateTime until,String model,String judge);
  @Update("""
      UPDATE auto_fp_runs SET status=#{status},photos=#{photos},judged=#{judged},excluded=#{excluded},false_boxes=#{falseBoxes},
        real_boxes=#{realBoxes},memory_added=#{memoryAdded},external_id=#{external}::uuid,message=#{message},detail=#{detail}::jsonb,finished_at=now()
      WHERE id=#{id}::uuid""")
  void finishRun(String id,String status,Integer photos,Integer judged,Integer excluded,Integer falseBoxes,Integer realBoxes,
      Integer memoryAdded,String external,String message,String detail);
  @Update("UPDATE auto_fp_runs SET pipeline_id=#{pipeline}::uuid,message=#{message} WHERE id=#{id}::uuid") void started(String id,String pipeline,String message);
  /** 마지막으로 학습을 시작한 실행 이후 판별해 데이터셋에 넣은 사진 수(학습 시작 기준). */
  @Select("""
      SELECT coalesce(sum(judged),0)::int FROM auto_fp_runs WHERE status='DONE' AND pipeline_id IS NULL
        AND started_at>coalesce((SELECT max(started_at) FROM auto_fp_runs WHERE pipeline_id IS NOT NULL),'-infinity'::timestamptz)""")
  int untrained();

  /**
   * 판별 대상: 관리자가 처리하지 않은 오탐 의심 사진. Claude 판별은 Gemma 결과를 쓰지 않으므로 Gemma 확인을 기다리지 않는다.
   * 검증·시연 장치와 테스트 영상 카메라는 뺀다.
   * deviceId는 검증 테스트가 자기 장치의 사진만 가져가게 할 때 쓴다(작업은 비워 둔다).
   */
  String ELIGIBLE="""
      FROM fp_checks f JOIN detection_snapshots s USING (batch_id,captured_at)
      WHERE (f.review_status IS NULL OR f.review_status IN ('PENDING','NOT_NEEDED'))
        AND f.camera_id NOT LIKE 'test-video%' AND f.captured_at&gt;=#{since} AND f.captured_at&lt;#{until}
        <choose><when test="deviceId != null">AND f.device_id=#{deviceId}</when>
        <otherwise>AND f.device_id NOT LIKE 'verify-%' AND f.device_id NOT LIKE 'demo-%'</otherwise></choose>""";
  record Candidate(String id,String batchId,OffsetDateTime capturedAt,String deviceId,String cameraId,String reviewStatus,int width,int height,String verdicts) {}
  @Select("<script>SELECT f.id::text,f.batch_id::text,f.captured_at,f.device_id,f.camera_id,f.review_status,s.width,s.height,f.verdicts::text "+ELIGIBLE
      +" ORDER BY f.captured_at,f.id LIMIT #{limit}</script>")
  List<Candidate> candidates(OffsetDateTime since,OffsetDateTime until,int limit,String deviceId);
  @Select("<script>SELECT count(*)::int "+ELIGIBLE+"</script>") int eligible(OffsetDateTime since,OffsetDateTime until,String deviceId);
  @Update("""
      UPDATE fp_checks SET review_status='AUTO',auto_verdicts=#{verdicts}::jsonb,auto_run_id=#{run}::uuid,reviewed_by=#{by},reviewed_at=now(),
        error=CASE WHEN status='QUEUED' THEN '자동 파이프라인 판별로 오탐 확인 생략' ELSE error END,
        finished_at=CASE WHEN status='QUEUED' THEN now() ELSE finished_at END,
        status=CASE WHEN status='QUEUED' THEN 'DONE' ELSE status END
      WHERE id=#{id}::uuid AND (review_status IS NULL OR review_status IN ('PENDING','NOT_NEEDED'))""")
  int judged(String id,String verdicts,String run,String by);

  /** 가장 최근에 장치에 적용된 모델. */
  @Select("SELECT model_id::text FROM model_deployments WHERE status='APPLIED' ORDER BY updated_at DESC,id LIMIT 1") String deployedModel();
  @Select("SELECT coalesce(r.name,m.label) FROM model_releases m LEFT JOIN training_runs r ON r.id=m.id WHERE m.id=#{id}::uuid") String modelName(String id);
  @Select("""
      SELECT id::text FROM external_datasets WHERE url LIKE 'local:%' AND status='READY'
        AND coalesce((counts->>'train')::int,0)>0 AND coalesce((counts->>'val')::int,0)>0
      ORDER BY created_at,id""") List<String> localDatasets();
  @Select("SELECT count(*) FROM external_datasets WHERE url=#{url}") int externalExists(String url);
  @Insert("""
      INSERT INTO external_datasets(id,url,workspace,project,version,status,name,yaml_path,classes,mapping,counts,created_at,finished_at)
      VALUES(#{id}::uuid,#{url},'auto',#{project},1,'READY',#{name},#{yaml},#{classes}::jsonb,#{mapping}::jsonb,#{counts}::jsonb,now(),now())""")
  void insertExternal(String id,String url,String project,String name,String yaml,String classes,String mapping,String counts);
  @Select("SELECT count(*) FROM pipelines WHERE source_kind='AUTO' AND stage IN ('COLLECTING','LABELING','DATASET')") int autoQueued();
  @Select("SELECT id::text FROM pipelines WHERE source_kind='AUTO' ORDER BY created_at DESC,id LIMIT 1") String latestAuto();
}
