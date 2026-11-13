"use client";
// Which data source the screen is showing (live engine or offline scenario file), and the plant header.
// Set by the screen that loads data; read by the app shell's top bar.
import { createContext, useContext, useMemo, useState, type ReactNode } from "react";
import type { Source } from "./api";

export interface Header {
  plantName: string;
  cluster: string;
  tariffId: string;
  tariffVerified: boolean;
  scenarioTitle: string;
}

interface SourceState {
  source: Source | null;
  header: Header | null;
  setSource: (s: Source) => void;
  setHeader: (h: Header) => void;
}

const Ctx = createContext<SourceState | null>(null);

export function SourceProvider({ children }: { children: ReactNode }) {
  const [source, setSource] = useState<Source | null>(null);
  const [header, setHeader] = useState<Header | null>(null);
  const value = useMemo(() => ({ source, header, setSource, setHeader }), [source, header]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useSource(): SourceState {
  const v = useContext(Ctx);
  if (!v) throw new Error("useSource must be used inside SourceProvider");
  return v;
}
