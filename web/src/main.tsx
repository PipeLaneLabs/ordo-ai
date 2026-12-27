import "@fontsource-variable/geist/index.css";
import "@fontsource-variable/geist-mono/index.css";
import "./styles/base.css";
import "./styles/home.css";
import "./styles/run.css";
import "./styles/files.css";
import "./styles/logs.css";
import "./styles/small.css";
import { MotionConfig } from "motion/react";
import { createRoot } from "react-dom/client";
import { App } from "./App";
import { server } from "./api";
import { Crash } from "./Crash";
import { type Recording, replay } from "./replay";

const recording = document.getElementById("recording")?.textContent;
const source = recording ? replay(JSON.parse(recording) as Recording[]) : server;

createRoot(document.getElementById("root")!).render(
  <MotionConfig reducedMotion="user">
    <Crash>
      <App source={source} />
    </Crash>
  </MotionConfig>,
);
