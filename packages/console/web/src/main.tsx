import React from "react";
import ReactDOM from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter } from "react-router-dom";
import App from "./App";
import { reloadForStaleChunk } from "./components/shell/PageErrorBoundary";
import { hoverLoading } from "./lib/hoverLoad";
import { AppErrorBoundary } from "./components/shell/AppErrorBoundary";
// The console's two typefaces, bundled so nothing is fetched (--text-face and --num-face in styles.css).
import "@fontsource-variable/inter/index.css";
import "@fontsource-variable/jetbrains-mono/index.css";
import "./styles.css";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      refetchOnWindowFocus: false,
      staleTime: 3_000,
    },
  },
});

// Vite's own signal that a page's preloaded dependencies are gone (a rebuild since this tab opened):
// reload once, the same remedy PageErrorBoundary applies to the page chunk itself.
// Not for a page only pointed at: the reader has not asked for it, and the reload would cost them this one.
window.addEventListener("vite:preloadError", (event) => {
  if (hoverLoading()) return;
  if (reloadForStaleChunk()) event.preventDefault();
});

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <AppErrorBoundary>
      <QueryClientProvider client={queryClient}>
        <BrowserRouter>
          <App />
        </BrowserRouter>
      </QueryClientProvider>
    </AppErrorBoundary>
  </React.StrictMode>,
);
