import { useCallback, useEffect, useRef, useState } from "react";

interface PollOptions<T> {
  /** How many ms to wait after an answer before the next question, or null to stop. */
  every?: (data: T | null) => number | null;
  /** Load again at once when this changes. */
  version?: number;
}

/** Load now, and keep the data fresh. An older answer never replaces a newer one. */
export function usePoll<T>(
  load: () => Promise<T>,
  { every = () => null, version = 0 }: PollOptions<T> = {},
) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const turn = useRef(0);
  const refresh = useCallback(async () => {
    const mine = ++turn.current;
    try {
      const next = await load();
      if (mine === turn.current) {
        setData(next);
        setError(null);
      }
    } catch (e) {
      if (mine === turn.current) setError(e instanceof Error ? e.message : String(e));
    }
  }, [load]);

  useEffect(() => {
    // It sets the state only after the server has answered.
    // oxlint-disable-next-line react/set-state-in-effect
    void refresh();
    // A new version is the reason to load again.
    // oxlint-disable-next-line react/exhaustive-effect-dependencies
  }, [refresh, version]);

  const wait = every(data);
  useEffect(() => {
    if (wait === null) return;
    let stopped = false;
    let timer: ReturnType<typeof setTimeout>;
    // The next question waits for the answer, however slow the connection is.
    const next = () => {
      timer = setTimeout(async () => {
        await refresh();
        if (!stopped) next();
      }, wait);
    };
    next();
    return () => {
      stopped = true;
      clearTimeout(timer);
    };
  }, [refresh, wait]);
  return { data, error, refresh };
}

/** Run an action once at a time, and keep the reason if it fails. */
export function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const act = async (action: () => Promise<unknown>) => {
    if (busy) return false;
    setBusy(true);
    setError(null);
    try {
      await action();
      return true;
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      return false;
    } finally {
      setBusy(false);
    }
  };
  return { busy, error, act };
}

/** The current time, once a second while it is needed. */
export function useNow(active: boolean) {
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    if (!active) return;
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [active]);
  return now;
}
