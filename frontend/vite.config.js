import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

const API = process.env.MEDLUCID_API || "http://127.0.0.1:8000";
const proxied = ["/auth", "/patient", "/doctor", "/admin", "/ml", "/clinix", "/health", "/docs", "/openapi.json"];

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: Object.fromEntries(proxied.map((p) => [p, { target: API, changeOrigin: true }])),
  },
});
