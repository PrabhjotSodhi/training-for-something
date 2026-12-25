import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

/** The same dashboard on GitHub Pages, over recorded answers. demo/record.py writes those beside it. */
export default defineConfig({
  base: "/training-for-something/",
  resolve: { alias: [{ find: /^\.\/ui\/Reach$/, replacement: "/src/demo/Reach.tsx" }] },
  plugins: [
    react(),
    {
      name: "demo-page",
      transformIndexHtml: {
        order: "pre",
        // The page registers no service worker when the browser seems to have none.
        handler: (html) => ({
          html: html.replace("/src/main.tsx", "/src/demo/main.tsx").replace(/<link rel="manifest".*?>/, '<link rel="icon" href="/icon-192.png" />'),
          tags: [{ tag: "script", children: "delete Navigator.prototype.serviceWorker;", injectTo: "head-prepend" }],
        }),
      },
    },
  ],
  build: { outDir: "../demo/site", emptyOutDir: true },
});
