package com.example.central;

import jakarta.servlet.http.HttpServletRequest;
import java.util.Map;
import java.util.stream.Collectors;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.ResponseEntity;
import org.springframework.http.converter.HttpMessageNotReadableException;
import org.springframework.web.bind.MethodArgumentNotValidException;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.method.annotation.HandlerMethodValidationException;
import org.springframework.web.method.annotation.MethodArgumentTypeMismatchException;
import org.springframework.web.server.ResponseStatusException;

@RestControllerAdvice
public class ApiErrors {
  private static final Logger log = LoggerFactory.getLogger(ApiErrors.class);

  @ExceptionHandler(ResponseStatusException.class)
  ResponseEntity<?> status(ResponseStatusException e) {
    return ResponseEntity.status(e.getStatusCode())
        .body(Map.of("error", e.getReason() == null ? "REQUEST_FAILED" : e.getReason()));
  }

  @ExceptionHandler(org.springframework.web.multipart.MaxUploadSizeExceededException.class)
  ResponseEntity<?> tooLarge(Exception e) {
    return ResponseEntity.status(413).body(Map.of("error", "FILE_TOO_LARGE"));
  }

  @ExceptionHandler({
    MethodArgumentNotValidException.class,
    HandlerMethodValidationException.class,
    MethodArgumentTypeMismatchException.class,
    HttpMessageNotReadableException.class,
    org.springframework.web.bind.MissingServletRequestParameterException.class,
    org.springframework.web.multipart.support.MissingServletRequestPartException.class
  })
  ResponseEntity<?> invalid(Exception e, HttpServletRequest req) {
    String detail;
    if (e instanceof MethodArgumentNotValidException m) {
      detail = m.getBindingResult().getFieldErrors().stream()
          .map(f -> f.getField() + ":" + f.getCode())
          .limit(5)
          .collect(Collectors.joining(","));
    } else {
      detail = e.getClass().getSimpleName();
    }
    log.warn("400 INVALID_REQUEST {} {} ({})", req.getMethod(), req.getRequestURI(), detail);
    return ResponseEntity.badRequest().body(Map.of("error", "INVALID_REQUEST"));
  }
}
