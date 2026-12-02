import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  // Relative asset paths, so the app also works under a path prefix (Home Assistant ingress).
  base: "./",
  server: { proxy: { "/api": "http://localhost:8765" } },
  build: { chunkSizeWarningLimit: 1200 },
});
