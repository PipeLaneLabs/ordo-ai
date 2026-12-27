import { useCallback, useEffect, useRef, useState } from "react";

/** Load now, and again every `every` ms while it is set. An older answer never replaces a newer one. */
export function usePoll<T>(load: () => Promise<T>, every: number | null) {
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
    void refresh();
  }, [refresh]);
  useEffect(() => {
    if (every === null) return;
    const timer = setInterval(() => void refresh(), every);
    return () => clearInterval(timer);
  }, [refresh, every]);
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

export function useNow(active: boolean) {
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    if (!active) return;
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [active]);
  return now;
}
