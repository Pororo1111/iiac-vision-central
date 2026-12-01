"use client";
import { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import {
  api,
  ApiError,
  authPost,
  csrfJson,
  type Device,
} from "../lib/api";
import LiveCamera from "./components/live-camera";
import { BeaconBar, IntrusionGrid } from "./components/intrusion-grid";
import SideNav from "./components/side-nav";
import Link from "next/link";
import { monitoringState, runtimeNames } from "../lib/device-status";
function timestamp(value: string | null) {
  return value
    ? new Date(value).toLocaleString("ko-KR", {
        month: "2-digit",
        day: "2-digit",
        hour: "2-digit",
        minute: "2-digit",
        second: "2-digit",
      })
    : "수신 전";
}
export default function Dashboard() {
  const router = useRouter();
  const [user, setUser] = useState("");
  const [devices, setDevices] = useState<Device[]>([]);
  const [intrusionTotal, setIntrusionTotal] = useState(0);
  const [refresh, setRefresh] = useState(0);
  const [error, setError] = useState("");
  const [lastUpdate, setLastUpdate] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [logoutBusy, setLogoutBusy] = useState(false);
  const [liveDevice, setLiveDevice] = useState<Device | null>(null);
  const [monitoringBusy, setMonitoringBusy] = useState("");
  const unauthorized = useCallback(() => router.replace("/login"), [router]);
  async function requestMonitoring(d: Device, action: "PAUSE" | "RESUME") {
    const verb = action === "PAUSE" ? "중지" : "재개";
    if (!window.confirm(`${d.name}의 감시를 ${verb}할까요? IoT가 다음 heartbeat(최대 약 5초)에 반영합니다.`)) return;
    setMonitoringBusy(d.deviceId);
    try {
      const updated = await csrfJson<Device>(`/devices/${encodeURIComponent(d.deviceId)}/monitoring`, { action });
      setDevices((current) => current.map((item) => (item.deviceId === updated.deviceId ? updated : item)));
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) router.replace("/login");
      else setError(`감시 ${verb} 요청을 보내지 못했습니다.`);
    } finally {
      setMonitoringBusy("");
    }
  }
  useEffect(() => {
    let active = true;
    api<{ username: string }>("/auth/me")
      .then((data) => {
        if (active) setUser(data.username);
      })
      .catch((e) => {
        if (active) {
          if (e instanceof ApiError && e.status === 401)
            router.replace("/login");
          else setError("서버에 연결할 수 없습니다. 새로고침해 주세요.");
        }
      });
    return () => {
      active = false;
    };
  }, [router, refresh]);
  useEffect(() => {
    if (!user) return;
    let active = true;
    let timer: ReturnType<typeof setTimeout>;
    const controller = new AbortController();
    async function load() {
      try {
        const d = await api<Device[]>("/devices", { signal: controller.signal });
        if (active) {
          setDevices(d);
          setLastUpdate(new Date().toISOString());
          setError("");
        }
      } catch (e) {
        if (active) {
          if (e instanceof ApiError && e.status === 401)
            router.replace("/login");
          else
            setError(
              "최신 정보를 받지 못했습니다. 마지막 수신 정보를 표시합니다.",
            );
        }
      } finally {
        if (active) {
          setLoading(false);
          timer = setTimeout(load, 5000);
        }
      }
    }
    setLoading(true);
    void load();
    return () => {
      active = false;
      controller.abort();
      clearTimeout(timer);
    };
  }, [user, refresh, router]);
  async function logout() {
    setLogoutBusy(true);
    try {
      await authPost("/auth/logout");
      router.replace("/login");
    } catch {
      setError("로그아웃에 실패했습니다. 다시 시도하세요.");
      setLogoutBusy(false);
    }
  }
  const online = devices.filter((d) => d.online).length;
  if (!user)
    return (
      <main className="auth-wait">
        <div className="brand">
          FIELD<span>CONTROL</span>
        </div>
        <p role="status">{error || "로그인 상태를 확인하고 있습니다…"}</p>
        {error && (
          <button onClick={() => setRefresh((v) => v + 1)}>다시 시도</button>
        )}
      </main>
    );
  return (
    <div className="console-shell">
      <SideNav active="dashboard" />
      <div className="console-main">
        <header className="topbar">
          <span>
            워크스페이스 <span className="divider">/</span>{" "}
            <strong>통합 관제</strong>
          </span>
          <div className="account">
            <span className="avatar">A</span>
            <span>{user}</span>
            <button
              className="text-button"
              onClick={logout}
              disabled={logoutBusy}
            >
              로그아웃
            </button>
          </div>
        </header>
        <main className="content" id="overview">
          <div className="page-heading">
            <div>
              <p className="eyebrow">OPERATIONS OVERVIEW</p>
              <h1>현장 모니터링</h1>
              <p className="muted">
                연결된 장치와 현장에서 발생한 이벤트를 확인하세요.
              </p>
            </div>
            <button
              onClick={() => setRefresh((v) => v + 1)}
              disabled={loading}
              className="refresh-button"
            >
              <span aria-hidden="true">↻</span> 새로고침
            </button>
          </div>
          <div className="update-line">
            <span className={`live-dot ${error ? "bad" : ""}`} />
            <span>{error ? "연결 확인 필요" : "5초마다 자동 갱신"}</span>
            <span className="last-update">
              마지막 갱신 {timestamp(lastUpdate)}
            </span>
          </div>
          {error && (
            <p className="error" role="alert">
              {error}
            </p>
          )}
          <BeaconBar onUnauthorized={unauthorized} />
          <section className="metrics" aria-label="장치 요약">
            <article>
              <p>
                전체 장치 <span>01</span>
              </p>
              <strong>
                {devices.length}
                <small>대</small>
              </strong>
              <span className="metric-caption">사전 등록된 현장 장치</span>
            </article>
            <article>
              <p>
                온라인 <span className="green">●</span>
              </p>
              <strong>
                {online}
                <small>대</small>
              </strong>
              <span className="metric-caption">최근 30초 이내 응답</span>
            </article>
            <article>
              <p>
                오프라인 <span className="gray">●</span>
              </p>
              <strong>
                {devices.length - online}
                <small>대</small>
              </strong>
              <span className="metric-caption">연결 확인이 필요한 장치</span>
            </article>
            <article>
              <p>
                침입 기록 <span>↗</span>
              </p>
              <strong>
                {intrusionTotal.toLocaleString()}
                <small>건</small>
              </strong>
              <span className="metric-caption">아래 침입 기록 조회 조건 기준</span>
            </article>
          </section>
          <section className="panel" id="devices">
            <div className="panel-heading">
              <div>
                <h2>
                  현장 장치 <span className="count">{devices.length}</span>
                </h2>
                <p>통신 연결과 감지 실행 상태를 따로 확인합니다.</p>
              </div>
              <span className="small-label">DEVICE STATUS</span>
            </div>
            <div className="table-scroll">
              <table>
                <thead>
                  <tr>
                    <th>장치</th>
                    <th>연결 상태</th>
                    <th>감지 상태</th>
                    <th>실행 모델</th>
                    <th>마지막 응답</th>
                    <th>감시 제어</th>
                    <th>실시간 영상</th>
                  </tr>
                </thead>
                <tbody>
                  {devices.map((d) => (
                    <tr
                      key={d.deviceId}
                      className="device-row"
                      onClick={(e) => {
                        if (!(e.target as HTMLElement).closest("button,a")) router.push(`/devices/${encodeURIComponent(d.deviceId)}`);
                      }}
                    >
                      <td>
                        <Link className="device-link" href={`/devices/${encodeURIComponent(d.deviceId)}`}>
                          <strong>{d.name}</strong>
                        </Link>
                        <span className="subline mono">{d.deviceId}</span>
                        {d.lastError && <span className="subline warn-text">{d.lastError}</span>}
                      </td>
                      <td>
                        <span
                          className={`badge ${d.online ? "success" : "neutral"}`}
                        >
                          {d.online ? "온라인" : "오프라인"}
                        </span>
                      </td>
                      <td>
                        {runtimeNames[d.runtimeStatus] || d.runtimeStatus}
                        {!d.online && d.runtimeStatus !== "UNKNOWN" && (
                          <span className="subline">마지막 보고 상태</span>
                        )}
                      </td>
                      <td className="mono model-cell">
                        {d.modelName || "모델 정보 없음"}
                      </td>
                      <td className="tabular">{timestamp(d.lastSeenAt)}</td>
                      <td>
                        {(() => {
                          const state = monitoringState(d);
                          const running = d.runtimeStatus === "RUNNING";
                          return (
                            <>
                              <button
                                className={running ? "monitor-stop" : "monitor-start"}
                                disabled={monitoringBusy === d.deviceId || state?.kind === "waiting"}
                                onClick={() => void requestMonitoring(d, running ? "PAUSE" : "RESUME")}
                              >
                                {running ? "감시 중지" : "감시 재개"}
                              </button>
                              {state && (
                                <span className={`subline ${state.kind === "issue" ? "warn-text" : ""}`}>
                                  {state.text}
                                  {state.kind === "issue" && d.online && (
                                    <>
                                      {" "}
                                      <Link href={`/devices/${encodeURIComponent(d.deviceId)}#logs`}>로그 보기</Link>
                                    </>
                                  )}
                                </span>
                              )}
                            </>
                          );
                        })()}
                      </td>
                      <td>
                        <button
                          className="camera-open"
                          disabled={!d.online}
                          onClick={() => setLiveDevice(d)}
                        >
                          {d.online ? "카메라 보기" : "오프라인"}
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {!devices.length && (
                <div className="empty">
                  {loading
                    ? "장치 목록을 불러오는 중…"
                    : "등록된 장치가 없습니다."}
                </div>
              )}
            </div>
          </section>
          <IntrusionGrid devices={devices} onUnauthorized={unauthorized} onTotal={setIntrusionTotal} />
          <footer className="page-footer">
            FIELD CONTROL{" "}
            <span>모든 시각은 접속 기기의 현지 시간으로 표시됩니다.</span>
          </footer>
        </main>
      </div>
      {liveDevice && <LiveCamera device={liveDevice} onClose={() => setLiveDevice(null)} />}
    </div>
  );
}
