import { createContext, useContext, useEffect, useState } from "react";
import type { ReactNode } from "react";
import { api } from "../api/client";
import type { User } from "../types";

// Auth/JWT is explicitly deferred (see docs/roadmap.md Phase 5): instead
// of a login flow, the app lets you pick which seeded user you're acting
// as, persisted in localStorage, and sends that user_id with every
// reservation/checkout request.
const STORAGE_KEY = "reservex.current_user_id";

interface CurrentUserContextValue {
  users: User[];
  currentUserId: string | null;
  setCurrentUserId: (userId: string) => void;
  loading: boolean;
  error: string | null;
}

const CurrentUserContext = createContext<CurrentUserContextValue | undefined>(undefined);

export function CurrentUserProvider({ children }: { children: ReactNode }) {
  const [users, setUsers] = useState<User[]>([]);
  const [currentUserId, setCurrentUserIdState] = useState<string | null>(
    () => localStorage.getItem(STORAGE_KEY),
  );
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    api
      .listUsers()
      .then((fetched) => {
        if (cancelled) return;
        setUsers(fetched);
        setCurrentUserIdState((prev) => {
          if (prev && fetched.some((u) => u.id === prev)) return prev;
          return fetched[0]?.id ?? null;
        });
      })
      .catch((err: Error) => {
        if (!cancelled) setError(err.message);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  function setCurrentUserId(userId: string) {
    localStorage.setItem(STORAGE_KEY, userId);
    setCurrentUserIdState(userId);
  }

  return (
    <CurrentUserContext.Provider value={{ users, currentUserId, setCurrentUserId, loading, error }}>
      {children}
    </CurrentUserContext.Provider>
  );
}

export function useCurrentUser(): CurrentUserContextValue {
  const ctx = useContext(CurrentUserContext);
  if (!ctx) throw new Error("useCurrentUser must be used within CurrentUserProvider");
  return ctx;
}
