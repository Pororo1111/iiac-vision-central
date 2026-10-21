package com.example.central;

import com.example.central.PipelineModels.*;
import jakarta.validation.Valid;
import java.util.UUID;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;

/** 자동 파이프라인(V39). 관리자 API는 세션+CSRF, 판별 작업 API는 loopback 워커 Bearer. */
@RestController
public class AutoFpController {
  final AutoFpService service;
  public AutoFpController(AutoFpService service) { this.service=service; }

  @GetMapping("/api/training/auto-pipeline") public AutoStatus status() { return service.status(); }
  @PutMapping("/api/training/auto-pipeline") public AutoStatus update(@Valid @RequestBody AutoUpdate body) { return service.update(body); }
  @PostMapping("/api/training/auto-pipeline/run") public ResponseEntity<AutoStatus> run() { return ResponseEntity.accepted().body(service.request()); }

  @PostMapping("/internal/ai/auto-pipeline/claim") public ResponseEntity<AutoJob> claim(@RequestParam(required=false) String deviceId) {
    var job=service.claim(deviceId); return job==null?ResponseEntity.noContent().build():ResponseEntity.ok(job);
  }
  @PostMapping("/internal/ai/auto-pipeline/runs/{id}/finish") public AutoRun finish(@PathVariable UUID id,@Valid @RequestBody AutoFinish body) {
    return service.finish(id,body);
  }
}
