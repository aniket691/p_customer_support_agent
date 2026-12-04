import { useContext } from "react";
import {
  SupportAuthContext,
  type SupportAuthContextValue,
} from "../features/support/supportContextDef";

export function useSupportAuth(): SupportAuthContextValue {
  const ctx = useContext(SupportAuthContext);
  if (!ctx) {
    throw new Error("useSupportAuth must be used within a SupportAuthProvider");
  }
  return ctx;
}
