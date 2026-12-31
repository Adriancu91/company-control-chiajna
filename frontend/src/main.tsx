import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, HashRouter } from "react-router-dom";
import { DEMO } from "./api/client";
import App from "./App";
import { AuthProvider } from "./auth/AuthContext";
import "./i18n";
import "@fontsource-variable/archivo/wght.css";
import "@fontsource-variable/manrope/wght.css";
import "./styles/app.css";
import { startSync } from "./offline/queue";

startSync();

// GitHub Pages has no server-side routing, so the demo build uses hash URLs.
const Router = DEMO ? HashRouter : BrowserRouter;

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <Router>
      <AuthProvider>
        <App />
      </AuthProvider>
    </Router>
  </StrictMode>,
);
