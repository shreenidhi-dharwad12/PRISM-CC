import { useSyncExternalStore } from "react";
import { auth, type User } from "../api/client";

export function useAuth(): User | null {
  return useSyncExternalStore(auth.subscribe, () => auth.user);
}
