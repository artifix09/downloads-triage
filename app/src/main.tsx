import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./App";
import { tauriBridge } from "./bridge";
import { BridgeProvider } from "./context";
import "./styles.css";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <BridgeProvider bridge={tauriBridge}>
      <App />
    </BridgeProvider>
  </StrictMode>,
);
