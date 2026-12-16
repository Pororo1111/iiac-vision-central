"use client";
import { useEffect, useRef, useState, type CSSProperties } from "react";
import { api, ApiError, csrfJson, type Device } from "../../lib/api";

export type Intrusion = {
  eventId: string;
  deviceId: string;
  deviceName: string;
  cameraId: string;
  zoneId: string;
  startedAt: string;
  endedAt: string | null;
  receivedAt: string;
  objectCount: number;
  /** ENDED 종료 수신, ACTIVE 진행 중(경광등 조건과 같음), NO_END 종료 기록 없음 */
  status: "ENDED" | "ACTIVE" | "NO_END";
  hasThumbnail: boolean;
  test: boolean;
};
type IntrusionPage = { items: Intrusion[]; total: number; page: number; size: number };
/** eventId가 null이면 START 없이 장치가 보고한 현재 침입 상태로 열린 것 */
/** kind: INTRUSION 비작업자 침입, FALL 영역 안 쓰러짐(IoT reason FALL_IN_ZONE), LIDAR 라이다 근접(cameraId=노드), DEVICE 그 밖의 장치 빨강 */
type BeaconCause = { kind: "INTRUSION" | "FALL" | "LIDAR" | "DEVICE"; eventId: string | null; deviceId: string; deviceName: string; cameraId: string; zoneId: string; occurredAt: string; objectCount: number };
type Lamp = "ON" | "OFF" | "UNKNOWN";
type SignalSource = { type: "INTRUSION" | "LIDAR"; id: string; state: string; color: string; stage: number | null; directionDeg: number | null; distanceMm: number | null };
/** 장치(IoT)가 카메라 침입·라이다 stage를 합쳐 보낸 색 */
type Signal = { deviceId: string; deviceName: string; color: "GREEN" | "YELLOW" | "RED"; workersOnly: boolean; reason: string | null; sources: SignalSource[]; since: string; silenced: boolean };
type Beacon = {
  /** 켤지 여부(한 색만): on 빨강(비작업자 침입), yellow 노랑(라이다 1m 이내·판정 불가), green 초록(빨강·노랑이 아니면 항상, 기본 색) */
  on: boolean;
  yellow: boolean;
  green: boolean;
  watching: number;
  /** 감시 중인 장치가 판정할 수 없다고 보고한 카메라가 있음(초록 꺼짐) */
  unknown: boolean;
  /** 워커가 보드에서 확인한 실제 상태 */
  state: Lamp;
  yellowState: Lamp;
  greenState: Lamp;
  connected: boolean;
  enabled: boolean;
  workerAlive: boolean;
  port: string | null;
  lastError: string | null;
  reportedAt: string | null;
  silencedAt: string | null;
  causes: BeaconCause[];
  yellowReason: string | null;
  signals: Signal[];
  maxHoldSeconds: number;
  paused: boolean;
  pausedUntil: string | null;
  pausedBy: string | null;
};

function redLabel(cause: BeaconCause | undefined) {
  switch (cause?.kind) {
    case "FALL": return "감시 영역 안 쓰러짐";
    case "LIDAR": return "라이다 근접";
    case "DEVICE": return "장치 경고";
    default: return "비작업자 침입";
  }
}

/** 라이다 소스 요약: "노드 2 · stage 1 · 0.42m · 135°" */
function lidarChip(s: SignalSource) {
  if (s.stage) return { tone: s.stage <= 1 ? "danger" : s.stage === 2 ? "warn" : "ok",
    text: `라이다 ${s.id} · ${s.distanceMm != null ? `${(s.distanceMm / 1000).toFixed(1)}m` : `stage ${s.stage}`}` };
  return s.state === "UNKNOWN" ? { tone: "off", text: `라이다 ${s.id} 끊김` } : { tone: "ok", text: `라이다 ${s.id}` };
}

const PAGE = 24;
/** 클립은 침입 시작 3초 전부터 종료 5초 뒤까지(/api/clips 합 120초 이하). 종료 기록이 없으면 시작 뒤 20초. */
const BEFORE = 3;
const AFTER_END = 5;

function clock(value: string) {
  return new Date(value).toLocaleString("ko-KR", { month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit" });
}
function seconds(i: Intrusion) {
  return i.endedAt ? Math.max(0, (new Date(i.endedAt).getTime() - new Date(i.startedAt).getTime()) / 1000) : null;
}
function duration(s: number) {
  return s < 60 ? `${s.toFixed(s < 10 ? 1 : 0)}초` : `${Math.floor(s / 60)}분 ${Math.round(s % 60)}초`;
}
function clipUrl(i: Intrusion) {
  const s = seconds(i);
  const after = Math.min(120 - BEFORE, s == null ? 20 : s + AFTER_END);
  const q = new URLSearchParams({ deviceId: i.deviceId, cameraId: i.cameraId, at: i.startedAt, before: String(BEFORE), after: after.toFixed(1) });
  return `/api/clips?${q}`;
}

/** 통합 관제 상단 경광등 상태(빨강·노랑·초록 중 하나). 2초마다 갱신한다. */
export function BeaconBar({ onUnauthorized }: { onUnauthorized: () => void }) {
  const [beacon, setBeacon] = useState<Beacon | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    let timer: ReturnType<typeof setTimeout>;
    async function load() {
      try {
        const b = await api<Beacon>("/beacon");
        if (active) { setBeacon(b); setError(""); }
      } catch (e) {
        if (active && e instanceof ApiError && e.status === 401) onUnauthorized();
        else if (active) setError("경광등 상태를 받지 못했습니다.");
      } finally {
        if (active) timer = setTimeout(load, 500);
      }
    }
    void load();
    return () => { active = false; clearTimeout(timer); };
  }, [onUnauthorized]);
  async function silence() {
    if (!window.confirm("경광등을 끌까요? 지금 진행 중인 침입·주의 신호로는 다시 켜지지 않고, 새로 들어오면 다시 켜집니다.")) return;
    setBusy(true);
    try { setBeacon(await csrfJson<Beacon>("/beacon/silence")); }
    catch { setError("경광등을 끄지 못했습니다."); }
    finally { setBusy(false); }
  }
  async function pause(minutes: number) {
    setBusy(true);
    try { setBeacon(await csrfJson<Beacon>("/beacon/pause", { minutes })); }
    catch { setError("경광등을 일시정지하지 못했습니다."); }
    finally { setBusy(false); }
  }
  async function resume() {
    setBusy(true);
    try { setBeacon(await csrfJson<Beacon>("/beacon/resume")); }
    catch { setError("일시정지를 해제하지 못했습니다."); }
    finally { setBusy(false); }
  }
  if (!beacon) return error ? <p className="error">{error}</p> : null;
  const red = beacon.state === "ON";
  const yellow = beacon.yellowState === "ON";
  const green = beacon.greenState === "ON";
  const lidars = beacon.signals.flatMap((g) => g.sources.filter((s) => s.type === "LIDAR"));
  const problem = !beacon.enabled ? "경광등 사용 안 함(BEACON_ENABLED=0)"
    : !beacon.workerAlive ? "경광등 워커 응답 없음"
    : !beacon.connected ? (beacon.lastError || "경광등 보드 연결 끊김") : "";
  const cause = beacon.causes[0];
  const title = problem ? "경광등 확인 필요"
    : beacon.paused ? `일시정지 · ${clock(beacon.pausedUntil!)}까지`
    : red ? `빨강 · ${redLabel(cause)}`
    : yellow ? "노랑 · 주의"
    : green ? (beacon.watching === 0 ? "초록 · 감시 중인 장치 없음" : "초록 · 정상 감시 중")
    : beacon.on ? "빨강 켜는 중…"
    : beacon.yellow ? "노랑 켜는 중…"
    : beacon.watching === 0 ? "꺼짐 · 감시 중인 장치 없음"
    : "꺼짐 · 침입·주의 진행 중(관리자가 끔)";
  const detail = beacon.paused
    ? `${beacon.pausedBy ?? "관리자"}가 일시정지했습니다. 이 시각이 지나면 자동으로 다시 켜집니다${beacon.on ? ` · 지금 원인: 빨강(${redLabel(cause)})` : beacon.yellow ? " · 지금 원인: 노랑" : ""}`
    : cause
    ? `${cause.deviceName}${cause.cameraId ? ` / ${cause.kind === "LIDAR" ? `라이다 ${cause.cameraId}` : cause.cameraId}` : ""} · ${clock(cause.occurredAt)}부터${beacon.causes.length > 1 ? ` 외 ${beacon.causes.length - 1}곳` : ""}${cause.eventId ? ` · 종료 신호가 없으면 ${Math.round(beacon.maxHoldSeconds / 60)}분 뒤 꺼집니다` : ""}`
    : problem || (beacon.yellow && beacon.yellowReason
      ? `${beacon.yellowReason} · 라이다 1m 이내 접근이나 판정할 수 없는 장치가 있으면 노랑입니다`
      : green || beacon.green
      ? ""
      : beacon.watching === 0 ? "감시가 멈췄거나 장치가 오프라인이라 상태를 확인할 수 없어 모두 끕니다"
      : "새 침입·주의 신호가 들어오면 다시 켜집니다");
  return (
    <section className={`beacon-bar ${beacon.paused ? "paused" : ""} ${red ? "red" : yellow ? "yellow" : green ? "green" : ""} ${problem ? "problem" : ""}`} aria-live="polite">
      <span className="beacon-lamps" aria-hidden="true">
        <span className={`beacon-lamp red ${red ? "lit" : ""}`} />
        <span className={`beacon-lamp yellow ${yellow ? "lit" : ""}`} />
        <span className={`beacon-lamp green ${green ? "lit" : ""}`} />
      </span>
      <div className="beacon-text">
        <strong>경광등 {title}</strong>
        {detail && <span>{detail}</span>}
        <span className="beacon-chips">
          <span className={`beacon-chip ${beacon.watching > 0 ? "ok" : "off"}`}>
            {beacon.watching > 0 ? `감시 ${beacon.watching}대` : "감시 장치 없음"}
          </span>
          {lidars.map((s) => { const c = lidarChip(s); return <span key={s.id} className={`beacon-chip ${c.tone}`}>{c.text}</span>; })}
        </span>
        {error && <span className="warn-text">{error}</span>}
      </div>
      {(beacon.on || red || beacon.yellow || yellow) && (
        <button className="beacon-off" onClick={() => void silence()} disabled={busy}>끄기</button>
      )}
      {beacon.paused
        ? <button className="beacon-off" onClick={() => void resume()} disabled={busy}>일시정지 해제</button>
        : <select className="beacon-pause" value="" disabled={busy} aria-label="경광등 일시정지"
            onChange={(e) => e.target.value && void pause(Number(e.target.value))}>
            <option value="">일시정지</option>
            {[5, 10, 30, 60, 120].map((m) => <option key={m} value={m}>{m < 60 ? `${m}분` : `${m / 60}시간`}</option>)}
          </select>}
    </section>
  );
}

function ClipDialog({ item, onClose }: { item: Intrusion; onClose: () => void }) {
  const [phase, setPhase] = useState<"loading" | "playing" | "missing" | "error">("loading");
  const [aspect, setAspect] = useState(16 / 9);
  const video = useRef<HTMLVideoElement>(null);
  const url = clipUrl(item);
  useEffect(() => {
    const key = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, [onClose]);
  async function failed() {
    // <video>는 상태 코드를 알려 주지 않아 한 번 더 물어 404(녹화 없음)와 다른 오류를 구분한다.
    try {
      const response = await fetch(url, { method: "GET", headers: { Range: "bytes=0-0" }, credentials: "same-origin" });
      setPhase(response.status === 404 ? "missing" : "error");
    } catch { setPhase("error"); }
  }
  const s = seconds(item);
  return (
    <div className="camera-backdrop" role="presentation" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <section className="camera-dialog" style={{ "--camera-aspect": aspect } as CSSProperties} role="dialog" aria-modal="true" aria-labelledby="clip-title">
        <header className="camera-heading">
          <div>
            <p className="eyebrow">INTRUSION CLIP</p>
            <h2 id="clip-title">{item.deviceName} · {item.cameraId}</h2>
            <span className="mono">{clock(item.startedAt)} · {s == null ? "종료 기록 없음" : `침입 ${duration(s)}`} · 비작업자 {item.objectCount}명</span>
          </div>
          <button onClick={onClose}>닫기</button>
        </header>
        <div className="camera-stage">
          <video ref={video} key={url} src={url} controls autoPlay muted playsInline
            onLoadedMetadata={(e) => { const v = e.currentTarget; if (v.videoWidth && v.videoHeight) setAspect(v.videoWidth / v.videoHeight); }}
            onPlaying={() => setPhase("playing")} onCanPlay={() => setPhase((p) => (p === "loading" ? "playing" : p))}
            onError={() => void failed()} />
          {phase !== "playing" && (
            <div className="camera-status">
              {phase === "loading" ? "클립을 불러오는 중…"
                : phase === "missing" ? "이 구간의 녹화가 없습니다. 송출 녹화는 송출 중일 때만 남고 30일 뒤 지워집니다."
                : "클립을 재생하지 못했습니다. 잠시 뒤 다시 시도하세요."}
            </div>
          )}
        </div>
        <footer className="camera-footer">
          <span>침입 시작 {BEFORE}초 전부터 {s == null ? "20초" : `종료 ${AFTER_END}초 뒤까지`} · 장치가 그린 오버레이 영상</span>
          <span className="mono">{item.zoneId}</span>
        </footer>
      </section>
    </div>
  );
}

function Tile({ item, onOpen }: { item: Intrusion; onOpen: () => void }) {
  const [broken, setBroken] = useState(false);
  const s = seconds(item);
  return (
    <button className={`intrusion-tile ${item.status === "ACTIVE" ? "active" : ""}`} onClick={onOpen} aria-label={`${clock(item.startedAt)} ${item.deviceName} ${item.cameraId} 침입 클립 재생`}>
      <span className="intrusion-thumb">
        {item.hasThumbnail && !broken
          ? <img src={`/api/intrusions/${item.eventId}/thumbnail`} alt="" loading="lazy" onError={() => setBroken(true)} />
          : <span className="intrusion-nothumb">사진 없음</span>}
        <span className="intrusion-play" aria-hidden="true">▶</span>
        <span className={`intrusion-state ${item.status.toLowerCase()}`}>
          {item.status === "ACTIVE" ? "진행 중" : item.status === "ENDED" ? duration(s ?? 0) : "종료 기록 없음"}
        </span>
        {item.test && <span className="intrusion-test">테스트 영상</span>}
      </span>
      <span className="intrusion-meta">
        <strong className="tabular">{clock(item.startedAt)}</strong>
        <span>{item.deviceName} · {item.cameraId}</span>
        <span className="subline">비작업자 {item.objectCount}명 · {item.zoneId}</span>
      </span>
    </button>
  );
}

/** 침입 시작마다 대표 사진(침입 순간 원본) 카드를 최신순 격자로 쌓고, 누르면 그 구간 클립을 재생한다. 5초마다 갱신한다. */
export function IntrusionGrid({ devices, onUnauthorized, onTotal }: { devices: Device[]; onUnauthorized: () => void; onTotal: (n: number) => void }) {
  const [data, setData] = useState<IntrusionPage>({ items: [], total: 0, page: 0, size: PAGE });
  const [deviceId, setDeviceId] = useState("");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [includeTest, setIncludeTest] = useState(false);
  const [page, setPage] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [open, setOpen] = useState<Intrusion | null>(null);
  useEffect(() => {
    let active = true;
    let timer: ReturnType<typeof setTimeout>;
    const controller = new AbortController();
    async function load() {
      try {
        if (from && to && new Date(from) > new Date(to)) { setError("조회 시작 시각은 종료 시각보다 빨라야 합니다."); return; }
        const q = new URLSearchParams({ page: String(page), size: String(PAGE), includeTest: String(includeTest) });
        if (deviceId) q.set("deviceId", deviceId);
        if (from) q.set("from", new Date(from).toISOString());
        if (to) q.set("to", new Date(to).toISOString());
        const result = await api<IntrusionPage>(`/intrusions?${q}`, { signal: controller.signal });
        if (active) { setData(result); onTotal(result.total); setError(""); }
      } catch (e) {
        if (!active) return;
        if (e instanceof ApiError && e.status === 401) onUnauthorized();
        else setError("침입 기록을 받지 못했습니다. 마지막 수신 정보를 표시합니다.");
      } finally {
        if (active) { setLoading(false); timer = setTimeout(load, 5000); }
      }
    }
    setLoading(true);
    void load();
    return () => { active = false; controller.abort(); clearTimeout(timer); };
  }, [deviceId, from, to, includeTest, page, onUnauthorized, onTotal]);
  const reset = (fn: () => void) => { fn(); setPage(0); };
  return (
    <section className="panel" id="events">
      <div className="panel-heading">
        <div>
          <h2>침입 기록 <span className="count">{data.total.toLocaleString()}</span></h2>
          <p>작업자가 아닌 사람이 영역에 들어온 순간입니다. 사진을 누르면 그 구간 녹화를 재생합니다.</p>
        </div>
        <span className="small-label">INTRUSIONS</span>
      </div>
      <div className="filters">
        <label>
          장치
          <select value={deviceId} onChange={(e) => reset(() => setDeviceId(e.target.value))}>
            <option value="">전체 장치</option>
            {devices.map((d) => <option value={d.deviceId} key={d.deviceId}>{d.name}</option>)}
          </select>
        </label>
        <label>
          시작 시각
          <input type="datetime-local" value={from} onChange={(e) => reset(() => setFrom(e.target.value))} />
        </label>
        <label>
          종료 시각
          <input type="datetime-local" value={to} onChange={(e) => reset(() => setTo(e.target.value))} />
        </label>
        <label className="intrusion-check">
          <input type="checkbox" checked={includeTest} onChange={(e) => reset(() => setIncludeTest(e.target.checked))} />
          테스트 영상 포함
        </label>
        <button className="reset-filter" onClick={() => reset(() => { setDeviceId(""); setFrom(""); setTo(""); setIncludeTest(false); })}>초기화</button>
      </div>
      {error && <p className="error" role="alert">{error}</p>}
      <div className="intrusion-grid" aria-busy={loading}>
        {data.items.map((item) => <Tile key={item.eventId} item={item} onOpen={() => setOpen(item)} />)}
      </div>
      {!data.items.length && (
        <div className="empty">
          <span className="empty-icon" aria-hidden="true">◎</span>
          <strong>{loading ? "침입 기록을 불러오는 중…" : "조회된 침입이 없습니다."}</strong>
          <p>새로운 침입이 감지되면 여기에 쌓입니다.</p>
        </div>
      )}
      <div className="pagination">
        <span>총 {data.total.toLocaleString()}건 · {page + 1} / {Math.max(1, Math.ceil(data.total / PAGE))} 페이지</span>
        <div>
          <button disabled={page === 0 || loading} onClick={() => setPage((v) => v - 1)}>← 이전</button>
          <button disabled={(page + 1) * PAGE >= data.total || loading} onClick={() => setPage((v) => v + 1)}>다음 →</button>
        </div>
      </div>
      {open && <ClipDialog item={open} onClose={() => setOpen(null)} />}
    </section>
  );
}
