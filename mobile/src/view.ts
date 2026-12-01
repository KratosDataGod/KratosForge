// What the phone's screens say about a run (MC-007): plain helpers with no React Native, so the
// tests run them in Node. A run is a row of the PC's feed (sidecar companion/feed.py, run()).

export interface Run {
  id: string;
  kind: string;
  name: string;
  state: string;
  started: number | null;
  ended: number | null;
  seconds: number | null;
  progress: { done: number; total: number | null; unit: string } | null;
  engine: string;
  can_cancel: boolean;
  message: string;
}

export interface Allowed {
  id: string;
  name: string;
  state: "ready" | "changed" | "missing" | string;
}

export const ACTIVE = new Set(["queued", "running", "cancelling"]);

const STATE: Record<string, { label: string; tone: "run" | "ok" | "fail" | "warn" }> = {
  queued: { label: "Queued", tone: "run" },
  running: { label: "Running", tone: "run" },
  cancelling: { label: "Cancelling", tone: "warn" },
  succeeded: { label: "Succeeded", tone: "ok" },
  failed: { label: "Failed", tone: "fail" },
  cancelled: { label: "Cancelled", tone: "warn" },
};

export function stateOf(run: Pick<Run, "state">): { label: string; tone: "run" | "ok" | "fail" | "warn" } {
  return STATE[run.state] ?? { label: "Unknown", tone: "warn" };
}

/** 0..1 when the run says how far it is, else null (the screen shows no bar). */
export function fraction(run: Pick<Run, "progress">): number | null {
  const p = run.progress;
  if (!p || !p.total) return null;
  return Math.max(0, Math.min(1, p.done / p.total));
}

export function progressText(run: Pick<Run, "progress">): string {
  const p = run.progress;
  if (!p) return "";
  const unit = p.unit.replace(/ies$/, "y").replace(/s$/, "");
  return p.total ? `${capital(unit)} ${Math.min(p.done + 1, p.total)} of ${p.total}` : `${p.done} ${p.unit} done`;
}

function capital(s: string): string {
  return s.charAt(0).toUpperCase() + s.slice(1);
}

/** "45 s", "4 min", "4 min 12 s" (exact), "2 h 5 min". */
export function duration(seconds: number | null, exact = false): string {
  if (seconds === null || !Number.isFinite(seconds) || seconds < 0) return "";
  const s = Math.round(seconds);
  if (s < 60) return `${s} s`;
  const m = Math.floor(s / 60);
  if (m < 60) return exact && s % 60 ? `${m} min ${s % 60} s` : `${m} min`;
  const h = Math.floor(m / 60);
  return m % 60 ? `${h} h ${m % 60} min` : `${h} h`;
}

/** How long ago, for "Updated" and "Last seen": "just now", "1 min ago", "3 h ago", then the date. */
export function ago(at: number | null, now: number): string {
  if (!at) return "never";
  const s = Math.max(0, now - at);
  if (s < 45) return "just now";
  if (s < 3600) return `${Math.round(s / 60)} min ago`;
  if (s < 86400) return `${Math.round(s / 3600)} h ago`;
  return new Date(at * 1000).toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

export function clock(at: number | null): string {
  return at ? new Date(at * 1000).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" }) : "";
}

/** The line under a run's name in the Jobs list. */
export function subline(run: Run, now: number): string {
  if (ACTIVE.has(run.state)) return run.started ? `Started ${clock(run.started)}` : "Waiting to start";
  const took = duration(run.seconds ?? (run.started && run.ended ? run.ended - run.started : null));
  const what = run.state === "failed" ? "Failed" : run.state === "cancelled" ? "Cancelled" : "Finished";
  const when = run.ended ? (now - run.ended < 86400 ? clock(run.ended) : ago(run.ended, now)) : "";
  return [when ? `${what} ${when}` : what, took].filter(Boolean).join(" · ");
}

export function engineLabel(engine: string): string {
  return engine === "fabric" ? "Fabric" : "This PC";
}

/** Why an allowed item can't start, and what to do, or "" when it can. */
export function allowedProblem(item: Allowed): string {
  if (item.state === "ready") return "";
  if (item.state === "changed") return "Changed since you allowed it. Allow it again on the PC.";
  if (item.state === "missing") return "It isn't on the PC any more.";
  return "It can't start now.";
}

/** The PC's answer to a command, as one sentence for the person. */
export function errorText(error: { code?: string; message?: string } | undefined): string {
  if (!error) return "Your PC didn't say what happened.";
  return error.message || `Your PC refused (${error.code || "unknown"}).`;
}
