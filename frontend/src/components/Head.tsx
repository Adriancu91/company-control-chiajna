import { createContext, useContext, useEffect, useState, type ReactNode } from "react";

/** The top bar names the screen you are on. A page sets its own title; the rest show the app name. */
export interface Head { title: string; sub?: string }
const Get = createContext<Head | null>(null);
const Set = createContext<(h: Head | null) => void>(() => undefined);

export function HeadProvider({ children }: { children: ReactNode }) {
  const [head, setHead] = useState<Head | null>(null);
  return <Set.Provider value={setHead}><Get.Provider value={head}>{children}</Get.Provider></Set.Provider>;
}

export const useCurrentHead = () => useContext(Get);

export function useHead(title: string | undefined, sub?: string) {
  const set = useContext(Set);
  useEffect(() => { set(title ? { title, sub } : null); }, [set, title, sub]);
  useEffect(() => () => set(null), [set]);
}
