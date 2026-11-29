import path from "node:path";
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

/**
 * The API is proxied so the browser only ever talks to one origin. That keeps
 * the cockpit deployable behind any reverse proxy and lets the VM preview
 * hostname work without CORS games.
 *
 * Hosts are allow-listed explicitly from the environment (comma separated), so
 * a cloud preview origin can reach the dev server without disabling Vite's
 * host protection or hard-coding a machine-specific name in the repository.
 */
const allowedHosts = (process.env.VITE_ALLOWED_HOSTS ?? "")
  .split(",")
  .map((host) => host.trim())
  .filter(Boolean);

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: {
      "@": path.resolve(__dirname, "src"),
      "@shared": path.resolve(__dirname, "../shared/src"),
    },
  },
  build: {
    rollupOptions: {
      output: {
        // three.js is the cockpit's renderer and nothing else uses it, so it is
        // its own chunk: the dashboard and the replay tables never pay for it.
        manualChunks: {
          three: ["three"],
          react: ["react", "react-dom"],
        },
      },
    },
  },
  server: {
    host: "0.0.0.0",
    port: 3000,
    strictPort: true,
    ...(allowedHosts.length > 0 ? { allowedHosts } : {}),
    fs: { allow: [path.resolve(__dirname, "..")] },
    proxy: {
      "/api": {
        target: process.env.VITE_API_PROXY ?? "http://127.0.0.1:8000",
        changeOrigin: true,
      },
    },
  },
});
