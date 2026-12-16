package com.example.central;

import com.example.central.IntrusionService.*;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import java.security.Principal;
import java.time.OffsetDateTime;
import java.util.UUID;
import org.springframework.core.io.FileSystemResource;
import org.springframework.http.CacheControl;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;

/** 침입 목록·대표 사진(관리자 세션)과 경광등(관리자 세션 / 워커 Bearer). V41. */
@RestController
public class IntrusionController {
  final IntrusionService service;
  public IntrusionController(IntrusionService service) { this.service=service; }

  @GetMapping("/api/intrusions")
  public Page intrusions(@RequestParam(required=false) @Size(max=64) String deviceId,
      @RequestParam(required=false) OffsetDateTime from,@RequestParam(required=false) OffsetDateTime to,
      @RequestParam(defaultValue="false") boolean includeTest,
      @RequestParam(defaultValue="0") @Min(0) @Max(1000000) int page,
      @RequestParam(defaultValue="24") @Min(1) @Max(60) int size) {
    return service.intrusions(deviceId,from,to,includeTest,page,size);
  }

  @GetMapping("/api/intrusions/{id}/thumbnail")
  public ResponseEntity<FileSystemResource> thumbnail(@PathVariable UUID id) {
    return ResponseEntity.ok().contentType(MediaType.IMAGE_JPEG)
        .cacheControl(CacheControl.maxAge(java.time.Duration.ofHours(1)).cachePrivate())
        .body(new FileSystemResource(service.thumbnail(id)));
  }

  @GetMapping("/api/beacon")
  public View beacon() { return service.view(); }

  @PostMapping("/api/beacon/silence")
  public View silence(Principal p) { return service.silence(p.getName()); }

  public record PauseBody(@NotNull @Min(1) @Max(480) Integer minutes) {}

  /** 경광등 일시정지(V46): minutes분 동안 세 색을 모두 끄고, 지나면 자동으로 다시 켠다. */
  @PostMapping("/api/beacon/pause")
  public View pause(@Valid @RequestBody PauseBody b,Principal p) { return service.pause(p.getName(),b.minutes()); }

  @PostMapping("/api/beacon/resume")
  public View resume(Principal p) { return service.resume(p.getName()); }

  /** state: 빨강, yellow: 노랑, green: 초록(생략하면 UNKNOWN). */
  public record SyncBody(@NotBlank @Pattern(regexp="ON|OFF|UNKNOWN") String state,
      @Pattern(regexp="ON|OFF|UNKNOWN") String yellow,@Pattern(regexp="ON|OFF|UNKNOWN") String green,boolean connected,boolean enabled,
      @Size(max=200) String port,@Size(max=500) String error,@Size(max=300) String reason) {}

  /** 워커가 0.5초마다 실제 상태를 보고하고 켤지 여부를 받는다. */
  @PostMapping("/internal/ai/beacon/sync")
  public Desired sync(@Valid @RequestBody SyncBody b) {
    return service.sync(new Report(b.state(),b.yellow()==null?"UNKNOWN":b.yellow(),b.green()==null?"UNKNOWN":b.green(),b.connected(),b.enabled(),b.port(),b.error(),b.reason()));
  }
}
