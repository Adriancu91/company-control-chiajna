import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";
import { VitePWA } from "vite-plugin-pwa";

// VITE_DEMO=1 builds the GitHub Pages preview: relative paths, hash routing, in-browser fake API.
const demo = process.env.VITE_DEMO === "1";
const root = demo ? "./" : "/";

export default defineConfig({
  base: root,
  plugins: [
    react(),
    VitePWA({
      registerType: "autoUpdate",
      includeAssets: ["icons/*.png", "icons/*.svg"],
      manifest: {
        name: demo ? "Company Control Chiajna – DEMO" : "Company Control Chiajna",
        short_name: demo ? "Control DEMO" : "Control",
        description: "Control operațional – transporturi, sigilii, pază, incidente",
        lang: "ro",
        start_url: root,
        scope: root,
        display: "standalone",
        orientation: "portrait",
        background_color: "#0B1F3A",
        theme_color: "#0B1F3A",
        icons: [
          { src: root + "icons/icon-192.png", sizes: "192x192", type: "image/png" },
          { src: root + "icons/icon-512.png", sizes: "512x512", type: "image/png" },
          { src: root + "icons/icon-512-maskable.png", sizes: "512x512", type: "image/png", purpose: "maskable" },
        ],
      },
      workbox: {
        navigateFallback: demo ? undefined : "/index.html",
        navigateFallbackDenylist: [/^\/api\//, /^\/healthz/],
        // API responses are never cached by the service worker (authenticated, per-user data).
        runtimeCaching: [],
        // phone notifications (push + tap to open); not in the demo build
        importScripts: demo ? [] : ["push-sw.js"],
      },
    }),
  ],
  server: {
    proxy: {
      "/api": "http://localhost:8000",
      "/healthz": "http://localhost:8000",
      "/.well-known/oauth-": "http://localhost:8000",
    },
  },
  test: {
    environment: "jsdom",
    globals: false,
  },
});
