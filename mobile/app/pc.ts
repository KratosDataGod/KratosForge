// The link to the PC for the screens: connect, reconnect with backoff, close while the app is in the
// background, and calls that mark when the PC was last seen. A refused phone (removed on the PC, or
// its pairing ended) stops trying and says so.
import * as LocalAuthentication from "expo-local-authentication";
import { useCallback, useEffect, useRef, useState } from "react";
import { AppState } from "react-native";
import { CompanionError, connect, wsDialer, type Answer, type Connection, type Paired } from "../out/client.js";
import type { Link } from "./ui";

export const dial = wsDialer(WebSocket as unknown as Parameters<typeof wsDialer>[0]);
const BACKOFF_MS = [0, 1000, 2000, 5000, 10000, 30000];
export const now = () => Date.now() / 1000;

export interface Pc {
  link: Link;
  lastSeen: number | null;
  refused: string;
  call: (name: string, args?: Record<string, unknown>) => Promise<Answer>;
  command: (name: string, args: Record<string, unknown>, requestId?: string) => Promise<Answer>;
}

export function usePc(paired: Paired): Pc {
  const [conn, setConn] = useState<Connection | null>(null);
  const [link, setLink] = useState<Link>("connecting");
  const [lastSeen, setLastSeen] = useState<number | null>(null);
  const [refused, setRefused] = useState("");
  const [retry, setRetry] = useState(0);
  const [active, setActive] = useState(AppState.currentState === "active");
  const attempts = useRef(0);

  useEffect(() => {
    const sub = AppState.addEventListener("change", (s) => setActive(s === "active"));
    return () => sub.remove();
  }, []);

  // In the background the connection closes; back in front it connects again at once.
  useEffect(() => {
    if (!active && conn) {
      conn.close();
      setConn(null);
      attempts.current = 0;
    }
  }, [active, conn]);

  useEffect(() => {
    if (conn || refused || !active) return;
    let stopped = false;
    const wait = BACKOFF_MS[Math.min(attempts.current, BACKOFF_MS.length - 1)];
    const timer = setTimeout(async () => {
      if (!attempts.current) setLink("connecting");
      try {
        const c = await connect(dial, paired);
        if (stopped) return c.close();
        attempts.current = 0;
        setConn(c);
        setLink("online");
        setLastSeen(now());
      } catch (err) {
        if (stopped) return;
        if (err instanceof CompanionError && err.code === "refused") setRefused(err.message);
        attempts.current += 1;
        setLink("offline");
        setRetry((n) => n + 1);
      }
    }, wait);
    return () => { stopped = true; clearTimeout(timer); };
  }, [paired, conn, refused, active, retry]);

  useEffect(() => () => conn?.close(), [conn]);

  const run = useCallback(async (go: (c: Connection) => Promise<Answer>) => {
    if (!conn) throw new CompanionError("offline", "Your PC isn't reachable right now.");
    try {
      const answer = await go(conn);
      setLastSeen(now());
      return answer;
    } catch (err) {
      conn.close();
      setConn(null);
      setLink("offline");
      throw err;
    }
  }, [conn]);

  const call = useCallback((name: string, args: Record<string, unknown> = {}) => run((c) => c.call(name, args)), [run]);
  const command = useCallback((name: string, args: Record<string, unknown>, requestId?: string) =>
    run((c) => c.command(name, args, requestId)), [run]);
  return { link, lastSeen, refused, call, command };
}

/** Poll a read while the screen shows. `load` returns the PC's answer; null until the first one. */
export function usePoll<T>(pc: Pc, load: (pc: Pc) => Promise<Answer>, everyMs: number, pick: (a: Answer) => T):
  { data: T | null; error: string; refresh: () => Promise<void>; refreshing: boolean } {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState("");
  const [refreshing, setRefreshing] = useState(false);
  const loadRef = useRef(load);
  loadRef.current = load;
  const pickRef = useRef(pick);
  pickRef.current = pick;
  const pcRef = useRef(pc);
  pcRef.current = pc; // pc changes on every answer (lastSeen): read it here, don't restart the polling
  const once = useCallback(async () => {
    try {
      const a = await loadRef.current(pcRef.current);
      if (a.ok) {
        setData(pickRef.current(a));
        setError("");
      } else setError(a.error?.message || "Your PC couldn't answer.");
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }, []);
  useEffect(() => {
    if (pc.link !== "online") return;
    once();
    const t = setInterval(once, everyMs);
    return () => clearInterval(t);
  }, [pc.link, once, everyMs]);
  const refresh = useCallback(async () => { setRefreshing(true); await once(); setRefreshing(false); }, [once]);
  return { data, error, refresh, refreshing };
}

/** Face ID, a fingerprint or the phone's passcode before a command. A phone with no screen lock
 * can't send commands. */
export async function confirmItsYou(why: string): Promise<{ ok: boolean; message: string }> {
  const level = await LocalAuthentication.getEnrolledLevelAsync();
  if (level === LocalAuthentication.SecurityLevel.NONE) {
    return { ok: false, message: "Set a screen lock on this phone first: cancelling or starting a run asks for it." };
  }
  const r = await LocalAuthentication.authenticateAsync({ promptMessage: why, disableDeviceFallback: false });
  return r.success ? { ok: true, message: "" } : { ok: false, message: "Not confirmed, so nothing was sent." };
}
