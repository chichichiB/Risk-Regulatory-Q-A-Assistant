import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// The FastAPI service has no CORS middleware, so the browser talks to the
// same origin and Vite forwards /api/* to the local API container.
const target = process.env.RISK_QA_API ?? "http://127.0.0.1:8000";
const proxy = {
  "/api": { target, changeOrigin: true, rewrite: (path) => path.replace(/^\/api/, "") },
};

export default defineConfig({
  plugins: [react()],
  server: { port: 5173, proxy },
  preview: { port: 4173, proxy },
});
