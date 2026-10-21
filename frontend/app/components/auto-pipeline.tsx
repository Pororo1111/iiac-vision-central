"use client";

import { useCallback, useEffect, useState } from "react";
import { api, ApiError, csrfJson } from "../../lib/api";

type BasePolicy = "DEPLOYED" | "LATEST" | "DEFAULT";
type Judge = "GEMMA" | "CLAUDE";
type Settings = { enabled: boolean; runAt: string; minSamples: number; epochs: number; basePolicy: BasePolicy; lastRunDate: string | null; lastResult: string | null; since: string | null; requestedAt: string | null; judge: Judge };
type Run = { id: string; status: "RUNNING" | "DONE" | "SKIPPED" | "FAILED"; triggerKind: "SCHEDULE" | "MANUAL"; since: string; until: string; photos: number | null; judged: number | null; excluded: number | null; falseBoxes: number | null; realBoxes: number | null; memoryAdded: number | null; pipelineId: string | null; message: string | null; startedAt: string; finishedAt: string | null };
type Status = { settings: Settings; pendingPhotos: number; untrainedPhotos: number; running: Run | null; runs: Run[]; nextRunAt: string; latestPipelineId: string | null; deployedModelId: string | null; deployedModelName: string | null; localDatasets: number };
const errors: Record<string, string> = { AUTO_RUNNING: "이미 판별 작업이 진행 중입니다." };
const policyNames: Record<BasePolicy, string> = { DEPLOYED: "장치에 적용된 모델에서 이어학습", LATEST: "최근 평가 통과 모델에서 이어학습", DEFAULT: "현장 기본 모델" };
const statusNames = { RUNNING: "판별 중", DONE: "완료", SKIPPED: "건너뜀", FAILED: "실패" };
const judgeNames: Record<Judge, string> = { GEMMA: "Gemma", CLAUDE: "Claude" };
const judgeHints: Record<Judge, string> = { GEMMA: "기억·유사 사례·Gemma 재확인 · 무료", CLAUDE: "Claude 헤드리스 · 사진당 약 $0.02" };
const time = (value: string) => new Date(value).toLocaleString("ko-KR", { month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit" });

/** 매일 정해진 시각에 오탐 의심 사진을 Gemma(설정으로 Claude)가 판별해 보강 데이터셋·오탐 판단 기억을 쌓고 학습하는 전역 자동 파이프라인. */
export default function AutoPipeline({ onStarted }: { onStarted: () => void }) {
  const [status, setStatus] = useState<Status | null>(null);
  const [draft, setDraft] = useState<Settings | null>(null);
  const [editing, setEditing] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const refresh = useCallback(async (signal?: AbortSignal) => {
    const data = await api<Status>("/training/auto-pipeline", { signal });
    if (!signal?.aborted) setStatus(data);
  }, []);
  useEffect(() => {
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    async function poll() {
      try { await refresh(controller.signal); } catch { /* 목록 화면의 오류 표시를 따른다. */ }
      if (!controller.signal.aborted) timer = setTimeout(poll, 5000);
    }
    void poll();
    return () => { controller.abort(); clearTimeout(timer); };
  }, [refresh]);
  async function save(next: Settings) {
    setError(""); setMessage("");
    try {
      const csrf = await api<{ headerName: string; token: string }>("/auth/csrf");
      const data = await api<Status>("/training/auto-pipeline", { method: "PUT", headers: { [csrf.headerName]: csrf.token, "Content-Type": "application/json" },
        body: JSON.stringify({ enabled: next.enabled, runAt: next.runAt.slice(0, 5), minSamples: next.minSamples, epochs: next.epochs, basePolicy: next.basePolicy, judge: next.judge }) });
      setStatus(data); setEditing(false); setMessage("자동 파이프라인 설정을 저장했습니다.");
    } catch (cause) { setError(cause instanceof ApiError ? `설정을 저장하지 못했습니다 (${cause.message}).` : "서버에 연결하지 못했습니다."); }
  }
  async function runNow() {
    setError(""); setMessage("");
    try { await csrfJson("/training/auto-pipeline/run", {}); setMessage("요청했습니다. 1분 안에 오탐 의심 사진 판별을 시작합니다."); onStarted(); await refresh(); }
    catch (cause) { setError(cause instanceof ApiError ? errors[cause.message] ?? `실행하지 못했습니다 (${cause.message}).` : "서버에 연결하지 못했습니다."); }
  }
  if (!status) return <section className="auto-pipeline"><p className="muted">자동 파이프라인 상태를 불러오는 중입니다.</p></section>;
  const s = status.settings;
  const percent = Math.min(100, status.untrainedPhotos / s.minSamples * 100);
  const next = time(status.nextRunAt);
  const busy = !!status.running || !!s.requestedAt;
  const nodes = [
    { title: "오탐 의심 사진", value: `${status.pendingPhotos}장`, hint: s.since ? `${time(s.since)}부터 · 장치 원본` : "장치 원본" },
    { title: `${judgeNames[s.judge]} 판별`, value: status.running ? "판별 중" : s.requestedAt ? "시작 대기" : `매일 ${s.runAt.slice(0, 5)}`, hint: `박스별 정탐·오탐 · ${judgeHints[s.judge]}` },
    { title: "보강 데이터셋 · 기억", value: `로컬 ${status.localDatasets}개`, hint: "날짜별 데이터셋 · pgvector 오탐 기억" },
    { title: "학습", value: `${status.untrainedPhotos} / ${s.minSamples}장`, hint: `${s.epochs} epoch · ${s.basePolicy === "DEPLOYED" && status.deployedModelName ? status.deployedModelName : policyNames[s.basePolicy]}` },
  ];
  return <section className={`auto-pipeline ${s.enabled ? "on" : "off"}`} aria-label="자동 파이프라인">
    <header className="collection-heading">
      <div><p className="eyebrow">상시 운영</p><h2>자동 파이프라인</h2>
        <p className="muted">{s.enabled ? `다음 실행 ${next} · 오탐 의심 사진을 ${judgeNames[s.judge]}가 판별해 보강 데이터셋·오탐 판단 기억을 쌓고, 판별 사진이 ${s.minSamples}장 이상 쌓이면 학습합니다(배포는 하지 않음).` : "꺼져 있습니다. 켜면 매일 정해진 시각에 실행합니다."}</p></div>
      <div className="training-actions">
        <label className="switch"><input type="checkbox" checked={s.enabled} onChange={e => void save({ ...s, enabled: e.target.checked })} /><span>{s.enabled ? "켜짐" : "꺼짐"}</span></label>
        <button onClick={() => { setDraft(s); setEditing(!editing); }}>{editing ? "설정 닫기" : "설정"}</button>
        <button className="primary" disabled={busy} onClick={() => void runNow()}>지금 실행</button>
      </div>
    </header>
    {error && <p className="training-error" role="alert">{error}</p>}{message && <p className="training-success" role="status">{message}</p>}
    <ol className="auto-flow">{nodes.map((node, index) => <li key={node.title} className={s.enabled ? "live" : ""} style={{ ["--i" as string]: index }}>
      <span className="auto-flow-title">{node.title}</span><strong>{node.value}</strong><small>{node.hint}</small>
      {index === 3 && <span className="auto-gauge" role="progressbar" aria-valuemin={0} aria-valuemax={s.minSamples} aria-valuenow={status.untrainedPhotos}><span style={{ width: `${percent}%` }} /></span>}
    </li>)}</ol>
    {status.runs.length > 0 && <div className="table-scroll"><table className="auto-runs">
      <thead><tr><th>시작</th><th>상태</th><th>판별 사진</th><th>데이터셋</th><th>오탐·정탐 박스</th><th>기억</th><th>결과</th></tr></thead>
      <tbody>{status.runs.map(run => <tr key={run.id}>
        <td>{time(run.startedAt)}{run.triggerKind === "MANUAL" ? " · 수동" : ""}</td>
        <td>{statusNames[run.status]}</td>
        <td>{run.photos ?? "-"}</td>
        <td>{run.judged ?? "-"}{run.excluded ? ` (제외 ${run.excluded})` : ""}</td>
        <td>{run.falseBoxes ?? "-"} · {run.realBoxes ?? "-"}</td>
        <td>{run.memoryAdded ?? "-"}</td>
        <td>{run.message ?? ""}</td>
      </tr>)}</tbody></table></div>}
    {s.lastResult && <p className="muted">최근 실행: {s.lastRunDate ?? ""} {s.lastResult}</p>}
    {editing && draft && <div className="auto-settings">
      <label>실행 시각(한국 시간) <input type="time" value={draft.runAt.slice(0, 5)} onChange={e => setDraft({ ...draft, runAt: e.target.value })} /></label>
      <label>학습 시작 최소 판별 사진 <input type="number" min={1} max={1000} value={draft.minSamples} onChange={e => setDraft({ ...draft, minSamples: Number(e.target.value) })} /></label>
      <label>Epoch <input type="number" min={1} max={100} value={draft.epochs} onChange={e => setDraft({ ...draft, epochs: Number(e.target.value) })} /></label>
      <label>판별 <select value={draft.judge} onChange={e => setDraft({ ...draft, judge: e.target.value as Judge })}>
        {(Object.keys(judgeNames) as Judge[]).map(key => <option key={key} value={key}>{judgeNames[key]} · {judgeHints[key]}</option>)}</select></label>
      <label>베이스 모델 <select value={draft.basePolicy} onChange={e => setDraft({ ...draft, basePolicy: e.target.value as BasePolicy })}>
        {(Object.keys(policyNames) as BasePolicy[]).map(key => <option key={key} value={key}>{policyNames[key]}</option>)}</select></label>
      <button className="primary" onClick={() => void save(draft)}>저장</button>
    </div>}
  </section>;
}
