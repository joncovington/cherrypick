import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  test: { setupFiles: ["./test/clock.ts"] },
  server: {
    port: 5173,
    proxy: {
      "/api": { target: "http://127.0.0.1:5070", changeOrigin: false },
      "/ws": { target: "ws://127.0.0.1:5070", ws: true },
    },
  },
});
