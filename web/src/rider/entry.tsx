/** Rider app (book.abatransport.app). Same type and colours as abatransport.com. */
import React from "react";
import ReactDOM from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import "@fontsource/atkinson-hyperlegible/400.css";
import "@fontsource/atkinson-hyperlegible/700.css";
import "@fontsource/barlow-condensed/600.css";
import "@fontsource/barlow-condensed/700.css";
import "leaflet/dist/leaflet.css";
import "./rider.css";
import RiderApp from "./RiderApp";

export function mount(el: HTMLElement) {
  const meta = document.querySelector('meta[name="theme-color"]');
  meta?.setAttribute("content", "#0e3049");
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: 1, refetchOnWindowFocus: true } } });
  ReactDOM.createRoot(el).render(
    <React.StrictMode>
      <QueryClientProvider client={queryClient}>
        <RiderApp />
      </QueryClientProvider>
    </React.StrictMode>,
  );
}
