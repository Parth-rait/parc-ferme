/// <reference types="vitest" />
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// Dev server on 5173: the API allows only this origin (CORS) while it is in development.
export default defineConfig({
  plugins: [react()],
  server: { port: 5173, strictPort: true },
  preview: { port: 5173, strictPort: true },
  build: { chunkSizeWarningLimit: 1500 }, // plotly.js-basic is about 1 MB
  test: {
    environment: "node", // the tests cover the pure functions, not a browser
    include: ["src/**/*.test.ts"],
  },
});
