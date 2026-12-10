import { createContext, useContext, type ReactNode } from "react";
import { tauriBridge, type Bridge } from "./bridge";

const BridgeContext = createContext<Bridge>(tauriBridge);

export function BridgeProvider({ bridge, children }: { bridge: Bridge; children: ReactNode }) {
  return <BridgeContext.Provider value={bridge}>{children}</BridgeContext.Provider>;
}

export function useBridge(): Bridge {
  return useContext(BridgeContext);
}
