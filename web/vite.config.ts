import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

// In development the API runs on :8000; the dev server proxies /api (and the WebSocket) to it.
export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    port: 5173,
    proxy: { "/api": { target: process.env.VITE_API_PROXY ?? "http://localhost:8000", ws: true, changeOrigin: true } },
  },
  preview: {
    port: 8080,
    proxy: { "/api": { target: process.env.VITE_API_PROXY ?? "http://localhost:8000", ws: true, changeOrigin: true } },
  },
  build: { rollupOptions: { output: { manualChunks: { echarts: ["echarts"], react: ["react", "react-dom", "react-router-dom", "@tanstack/react-query"] } } }, chunkSizeWarningLimit: 1200 },
  test: { environment: "jsdom", globals: true, setupFiles: ["./src/test-setup.ts"] },
} as any);
