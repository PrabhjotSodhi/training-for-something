import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react()],
  build: {
    outDir: "../src/tfs/web/dashboard",
    emptyOutDir: true,
    rollupOptions: { input: ["index.html", "offline.html"] },
  },
});
