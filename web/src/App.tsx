import { useEffect, useState } from "react";
import { isSignedIn, whenSignedOut } from "./api";
import { Home } from "./Home";
import { Login } from "./Login";
import { RunPage } from "./RunPage";
import type { Source } from "./types";

const runInAddress = () => /^#\/run\/([\w-]+)$/.exec(window.location.hash)?.[1] ?? null;

export function App({ source }: { source: Source }) {
  const [signedIn, setSignedIn] = useState(source.recorded || isSignedIn());
  const [run, setRun] = useState(runInAddress);
  useEffect(() => whenSignedOut(() => setSignedIn(false)), []);
  useEffect(() => {
    const follow = () => {
      setRun(runInAddress());
      window.scrollTo(0, 0);
    };
    window.addEventListener("hashchange", follow);
    return () => window.removeEventListener("hashchange", follow);
  }, []);
  const go = (id: string | null) => {
    setRun(id);
    window.scrollTo(0, 0);
    if (!source.recorded) window.location.hash = id ? `/run/${id}` : "/";
  };
  if (!signedIn) return <Login onDone={() => setSignedIn(true)} />;
  return run ? (
    <RunPage key={run} source={source} id={run} back={() => go(null)} />
  ) : (
    <Home source={source} open={go} />
  );
}
