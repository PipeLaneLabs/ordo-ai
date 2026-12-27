import { useEffect, useState } from "react";
import { isSignedIn, whenSignedOut } from "./api";
import { Home } from "./Home";
import { Login } from "./Login";
import { Logs } from "./Logs";
import { RunPage } from "./RunPage";
import type { Source } from "./types";

interface Place {
  run: string | null;
  logs: boolean;
}

const HOME: Place = { run: null, logs: false };

function placeInAddress(): Place {
  const match = /^#\/run\/([\w-]+)(\/logs)?$/.exec(window.location.hash);
  return match ? { run: match[1] ?? null, logs: match[2] !== undefined } : HOME;
}

const toAddress = ({ run, logs }: Place) => (run ? `#/run/${run}${logs ? "/logs" : ""}` : "#/");

export function App({ source }: { source: Source }) {
  const [signedIn, setSignedIn] = useState(source.recorded || isSignedIn());
  const [place, setPlace] = useState(placeInAddress);
  useEffect(() => whenSignedOut(() => setSignedIn(false)), []);
  useEffect(() => {
    const follow = () => {
      setPlace(placeInAddress());
      window.scrollTo(0, 0);
    };
    window.addEventListener("hashchange", follow);
    return () => window.removeEventListener("hashchange", follow);
  }, []);

  const go = (next: Place) => {
    setPlace(next);
    window.scrollTo(0, 0);
    if (!source.recorded) window.location.hash = toAddress(next);
  };
  const openLogs = (run: string) => {
    const logs = { run, logs: true };
    // A recording plays inside this page, so another window could not follow it.
    const opened =
      !source.recorded &&
      window.open(toAddress(logs), `ordo-logs-${run}`, "popup,width=1240,height=860");
    if (!opened) go(logs);
  };

  if (!signedIn) return <Login onDone={() => setSignedIn(true)} />;
  const { run, logs } = place;
  if (!run) return <Home source={source} open={(id) => go({ run: id, logs: false })} />;
  if (logs)
    return <Logs key={run} source={source} id={run} back={() => go({ run, logs: false })} />;
  return (
    <RunPage
      key={run}
      source={source}
      id={run}
      back={() => go(HOME)}
      openLogs={() => openLogs(run)}
    />
  );
}
