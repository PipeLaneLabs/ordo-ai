import react from "@vitejs/plugin-react";
import { viteSingleFile } from "vite-plugin-singlefile";
import { defineConfig } from "vitest/config";

const api = "http://localhost:8000";

// "replay" builds one HTML file that plays a recorded run without a server.
export default defineConfig(({ mode }) => ({
  base: "./",
  plugins: [react(), ...(mode === "replay" ? [viteSingleFile()] : [])],
  build: { outDir: mode === "replay" ? "dist-replay" : "dist" },
  server: { proxy: { "/workflow": api, "/auth": api } },
  test: { environment: "jsdom" },
}));
