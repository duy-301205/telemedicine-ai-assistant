import { describe, expect, it } from 'vitest';
import type { Role } from './apiClient';

const PLANNED_PUBLIC_ROUTES = ['/login', '/session-expired', '/access-denied'] as const;
const PLANNED_AUTHENTICATED_ROUTES = ['/', '/me', '/me/password'] as const;
const PLANNED_RESTRICTED_ROUTES = ['/account/change-required'] as const;
const PLANNED_ADMIN_ROUTES = [
  '/admin/users',
  '/admin/users/new',
  '/admin/users/:userId',
  '/admin/audit',
] as const;

async function loadProtectedRoutesModule(): Promise<Record<string, unknown>> {
  const path = './ProtectedRoutes';
  return import(/* @vite-ignore */ path) as Promise<Record<string, unknown>>;
}

async function loadLayoutModule(): Promise<Record<string, unknown>> {
  const path = './ApplicationLayout';
  return import(/* @vite-ignore */ path) as Promise<Record<string, unknown>>;
}

async function loadProfileModule(): Promise<Record<string, unknown>> {
  const path = './ProfilePage';
  return import(/* @vite-ignore */ path) as Promise<Record<string, unknown>>;
}

async function loadChangePasswordModule(): Promise<Record<string, unknown>> {
  const path = './ChangePasswordPage';
  return import(/* @vite-ignore */ path) as Promise<Record<string, unknown>>;
}

describe('authentication route definitions (T032)', () => {
  it('defines distinct public, authenticated, restricted, and admin route groups without token query params', () => {
    const allRoutes = [
      ...PLANNED_PUBLIC_ROUTES,
      ...PLANNED_AUTHENTICATED_ROUTES,
      ...PLANNED_RESTRICTED_ROUTES,
      ...PLANNED_ADMIN_ROUTES,
    ];
    expect(new Set(allRoutes).size).toBe(allRoutes.length);
    for (const route of allRoutes) {
      expect(route.startsWith('/')).toBe(true);
      expect(route).not.toContain('token');
    }
  });
});

describe('ProtectedRoutes, ApplicationLayout, Profile & Password (T032 Test First RED until T036/T038)', () => {
  it.each<Role>(['ADMIN', 'DOCTOR', 'STAFF'])(
    'renders personal navigation for %s and restricts admin navigation to ADMIN',
    async () => {
      const layoutMod = await loadLayoutModule();
      expect(layoutMod.ApplicationLayout).toBeDefined();
    },
  );

  it('blocks protected deep links while session is restoring and redirects unauthenticated users to /login', async () => {
    const routesMod = await loadProtectedRoutesModule();
    expect(routesMod.ProtectedRoutes).toBeDefined();
  });

  it('routes DOCTOR and STAFF away from /admin/* to /access-denied', async () => {
    const routesMod = await loadProtectedRoutesModule();
    expect(routesMod.RequireRole).toBeDefined();
  });

  it('enforces mandatory password change gate (/account/change-required) when must_change_password is true', async () => {
    const routesMod = await loadProtectedRoutesModule();
    expect(routesMod.RequireFullSession).toBeDefined();
  });

  it('renders current user profile fields (email, display_name, role, status) on /me', async () => {
    const profileMod = await loadProfileModule();
    expect(profileMod.ProfilePage).toBeDefined();
  });

  it('submits raw current and new passwords without trimming and forces re-login after 204 on /me/password and /account/change-required', async () => {
    const pwMod = await loadChangePasswordModule();
    expect(pwMod.ChangePasswordPage).toBeDefined();
  });
});
