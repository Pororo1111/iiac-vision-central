package com.example.central;

import static com.example.central.TrainingModels.BASE_MODEL;

import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import java.time.OffsetDateTime;
import java.util.List;
import java.util.UUID;

public final class PipelineModels {
  /** 관리자 응답용 외부 데이터셋. 로컬 경로(yaml_path)는 싣지 않는다. */
  public record External(String id,String url,String workspace,String project,Integer version,String status,String name,
      String classes,String mapping,String counts,String leaseToken,String error,OffsetDateTime createdAt,OffsetDateTime finishedAt,
      String phase,Integer progress) {}
  public record ExternalBeat(@NotNull UUID leaseToken,@Pattern(regexp="EXPORT|DOWNLOAD|EXTRACT|VALIDATE") String phase,@Min(0) @Max(100) Integer progress) {}
  public record ExternalRequest(@NotBlank @Size(max=300) String url) {}
  /** mapping[i]는 원본 클래스 i를 CLASSES 번호(0~5)로 바꾼 값이며 null은 버림이다. */
  public record ExternalComplete(@NotNull UUID leaseToken,@NotBlank @Size(max=200) String name,@Min(1) int version,
      @NotBlank @Size(max=500) String yamlPath,@NotNull @Size(min=1,max=200) List<@NotNull @Size(max=100) String> classes,
      @NotNull @Size(min=1,max=200) List<@Min(0) @Max(5) Integer> mapping,@NotBlank @Size(max=2000) String counts) {}
  /** 선택한 외부 데이터셋은 train·val 전체를 사용한다. */
  public record ExternalChoice(@NotNull UUID id) {}

  public record Source(@Size(max=10) List<@NotBlank @Size(max=64) String> deviceIds,@Min(1) @Max(200) Integer targetCount,
      Boolean includeExisting,@Size(max=200) List<@NotNull UUID> sampleIds,@Size(max=20) List<@NotNull UUID> importIds) {}
  public record Options(@NotNull @Pattern(regexp=BASE_MODEL) String baseModel,@Min(1) @Max(100) int epochs,
      @DecimalMin("0.5") @DecimalMax("0.95") double confidence) {}
  /** name은 쓰지 않는다. 학습 후 Gemma가 이름을 추천한다. */
  public record Create(@Size(max=100) String name,@NotNull @Pattern(regexp="IOT|UPLOAD|EXISTING|ROBOFLOW") String sourceKind,
      @NotNull @Valid Source source,@NotNull @Size(max=30) List<@NotNull @Valid ExternalChoice> external,@NotNull @Valid Options options) {}

  public record Pipeline(String id,String name,String sourceKind,String source,String external,String options,String stage,String runId,
      int sampleCount,int labeledCount,String message,String createdBy,OffsetDateTime createdAt,OffsetDateTime updatedAt,String nameStatus) {}
  /** 워커에 넘기는 이름 추천 요청. context는 데이터 구성·옵션·결과 요약 JSON이다. */
  public record NamingJob(String id,String context) {}
  public record NameResult(@NotBlank @Size(max=60) String name) {}
  public record Member(String id,String status,boolean busy) {}
  public record AutoSettings(boolean enabled,java.time.LocalTime runAt,int minSamples,int epochs,String basePolicy,
      java.time.LocalDate lastRunDate,String lastResult,OffsetDateTime updatedAt,OffsetDateTime since,OffsetDateTime requestedAt,String judge) {}
  /** minSamples: AUTO 학습을 시작할 최소 판별 사진 수(지난 학습 이후 누적). basePolicy DEPLOYED는 장치에 적용된 모델에서 이어학습한다. */
  public record AutoUpdate(boolean enabled,@NotNull @Pattern(regexp="([01]\\d|2[0-3]):[0-5]\\d") String runAt,
      @Min(1) @Max(1000) int minSamples,@Min(1) @Max(100) int epochs,@NotNull @Pattern(regexp="LATEST|DEFAULT|DEPLOYED") String basePolicy,
      @Pattern(regexp="GEMMA|CLAUDE") String judge) {}
  /** 자동 파이프라인 하루 실행 기록(V39). */
  public record AutoRun(String id,String status,String triggerKind,OffsetDateTime since,OffsetDateTime until,String modelId,Integer photos,
      Integer judged,Integer excluded,Integer falseBoxes,Integer realBoxes,Integer memoryAdded,String externalId,String pipelineId,
      String message,OffsetDateTime startedAt,OffsetDateTime finishedAt,String judge) {}
  /** 자동 파이프라인 화면용 상태. pendingPhotos는 다음 실행이 판별할 오탐 의심 사진, untrainedPhotos는 판별했지만 아직 학습에 안 쓴 사진 수. */
  public record AutoStatus(AutoSettings settings,int pendingPhotos,int untrainedPhotos,AutoRun running,List<AutoRun> runs,
      OffsetDateTime nextRunAt,String latestPipelineId,String deployedModelId,String deployedModelName,int localDatasets) {}
  /**
   * 판별 작업에 넘기는 오탐 의심 사진. path는 원본 사진(오버레이 없음) 로컬 경로, objects는 장치가 보낸 그 프레임 객체,
   * gemmaVerdicts는 오탐 확인(observer)이 이미 낸 박스별 Gemma 판정 JSON(아직이면 null).
   */
  public record AutoItem(String id,String batchId,OffsetDateTime capturedAt,String deviceId,String cameraId,String reviewStatus,
      String path,int width,int height,List<FpCheckService.Obj> objects,String gemmaVerdicts) {}
  /** judge: GEMMA(기본) 또는 CLAUDE. */
  public record AutoJob(String runId,String triggerKind,OffsetDateTime since,OffsetDateTime until,String modelId,String judge,List<AutoItem> items) {}
  /** verdicts: 자동 판별 JSON(판별자, 박스별 real·false·unsure, 사진 제외 여부). */
  public record AutoVerdict(@NotNull UUID fpCheckId,@NotBlank @Size(max=20000) String verdicts) {}
  public record AutoDataset(@NotBlank @Pattern(regexp="auto-fp-\\d{8}(-\\d{1,2})?") String name,@NotBlank @Size(max=500) String yamlPath,
      @NotNull @Size(min=1,max=20) List<@NotBlank @Pattern(regexp="[a-z_]{1,32}") String> classes,@NotBlank @Size(max=2000) String counts) {}
  public record AutoFinish(@NotBlank @Pattern(regexp="DONE|SKIPPED|FAILED") String status,@Min(0) Integer photos,@Min(0) Integer judged,
      @Min(0) Integer excluded,@Min(0) Integer falseBoxes,@Min(0) Integer realBoxes,@Min(0) Integer memoryAdded,
      @NotBlank @Size(max=500) String message,@Size(max=20000) String detail,@Valid AutoDataset dataset,
      @Size(max=2000) List<@NotNull @Valid AutoVerdict> verdicts) {}
  public record View(Pipeline pipeline,TrainingModels.RunView run,DeploymentMapper.Model release,List<DeploymentMapper.Deployment> deployments) {}
}
