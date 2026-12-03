import { createContext, useContext } from 'react';
import type { TokenResponse, User } from './apiClient';

export type AuthStatus =
  'restoring' | 'unauthenticated' | 'password_change_required' | 'authenticated';

export interface AuthContextValue {
  status: AuthStatus;
  user: User | null;
  sessionId: string | null;
  sessionExpired: boolean;
  logoutWarning: string | null;
  loginUser: (email: string, password: string) => Promise<TokenResponse>;
  logoutUser: () => Promise<void>;
  refreshAccessToken: () => Promise<TokenResponse | null>;
  authorizedRequest: <T>(requestFn: (accessToken: string) => Promise<T>) => Promise<T>;
  clearLocalSession: (options?: {
    expired?: boolean;
    warning?: string | null;
    broadcastRevoked?: boolean;
  }) => void;
}

export const AuthContext = createContext<AuthContextValue | null>(null);

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error('useAuth must be used within an AuthProvider');
  }
  return context;
}
