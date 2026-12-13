import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Separate loopback research entry; production app/router/proxy stay untouched.
export default defineConfig({
  plugins: [react()],
  server: {
    host: "127.0.0.1", port: 5175, strictPort: true,
    proxy: { "/api/research": { target: "http://127.0.0.1:8011", changeOrigin: false } },
  },
  preview: { host: "127.0.0.1", port: 5175, strictPort: true },
  build: { outDir: "dist-surface", rollupOptions: { input: "research-surface.html" } },
});
