import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";

// Tauri serves the built page itself; the dev server is for `tauri dev` only,
// on loopback, on a fixed port the host's config names.
export default defineConfig({
  plugins: [react()],
  clearScreen: false,
  server: { host: "127.0.0.1", port: 5173, strictPort: true },
  build: { target: "es2022", outDir: "dist", emptyOutDir: true },
  test: {
    environment: "jsdom",
    globals: true,
    include: ["src/test/**/*.test.tsx", "src/test/**/*.test.ts"],
  },
});
