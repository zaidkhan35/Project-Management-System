import { createContext, useContext } from "react";
import type { Operation, Row, Spec, Workspace } from "../services/types";
export interface AppContextValue {
  data: Workspace;
  spec: Spec;
  operations: Operation[];
  open: (name: string, context?: Row, prefill?: Row) => void;
  refresh: () => void;
  person: (id?: number) => string;
  project: (id?: number) => string;
  task: (id?: number) => string;
}
export const AppContext = createContext<AppContextValue | null>(null);
export function useApp() {
  const context = useContext(AppContext);
  if (!context) throw new Error("Workspace unavailable");
  return context;
}
