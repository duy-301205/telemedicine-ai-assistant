export type SessionBroadcastEvent =
  | {
      type: 'SESSION_CHANGED';
      senderTabId: string;
      sessionId: string;
    }
  | {
      type: 'SESSION_LOGGED_OUT';
      senderTabId: string;
      sessionId?: string;
      confirmed: boolean;
    }
  | {
      type: 'SESSION_REVOKED';
      senderTabId: string;
      sessionId?: string;
    };

export type SessionBroadcastPayload = SessionBroadcastEvent extends infer E
  ? E extends SessionBroadcastEvent
    ? Omit<E, 'senderTabId'>
    : never
  : never;

export interface SessionCoordinator {
  readonly tabId: string;
  runWithSessionLock: <T>(operation: () => Promise<T>) => Promise<T>;
  broadcast: (event: SessionBroadcastPayload) => void;
  subscribe: (listener: (event: SessionBroadcastEvent) => void) => () => void;
  hasUnconfirmedLogout: () => boolean;
  setUnconfirmedLogout: (value: boolean) => void;
  close: () => void;
}

export interface CreateSessionCoordinatorOptions {
  channelName?: string;
  lockName?: string;
  storageKey?: string;
}

const DEFAULT_CHANNEL_NAME = 'telemedicine_auth_channel';
const DEFAULT_LOCK_NAME = 'telemedicine_auth_session_lock';
const DEFAULT_UNCONFIRMED_LOGOUT_KEY = 'telemedicine_logout_unconfirmed';

function generateTabId(): string {
  if (typeof globalThis.crypto?.randomUUID === 'function') {
    return globalThis.crypto.randomUUID();
  }
  return `tab-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

function isPlainObject(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function isValidBroadcastEvent(value: unknown): value is SessionBroadcastEvent {
  if (!isPlainObject(value) || typeof value.senderTabId !== 'string') {
    return false;
  }
  if (value.type === 'SESSION_CHANGED') {
    return typeof value.sessionId === 'string';
  }
  if (value.type === 'SESSION_LOGGED_OUT') {
    return typeof value.confirmed === 'boolean';
  }
  if (value.type === 'SESSION_REVOKED') {
    return true;
  }
  return false;
}

/**
 * Coordinates cookie-mutating auth operations across same-origin tabs via Web Locks
 * and broadcasts non-sensitive session lifecycle signals via BroadcastChannel.
 * Never transmits access tokens, passwords, or refresh credentials.
 */
export function createSessionCoordinator(
  options: CreateSessionCoordinatorOptions = {},
): SessionCoordinator {
  const tabId = generateTabId();
  const channelName = options.channelName ?? DEFAULT_CHANNEL_NAME;
  const lockName = options.lockName ?? DEFAULT_LOCK_NAME;
  const storageKey = options.storageKey ?? DEFAULT_UNCONFIRMED_LOGOUT_KEY;

  const listeners = new Set<(event: SessionBroadcastEvent) => void>();
  let fallbackQueue: Promise<unknown> = Promise.resolve();
  let memoryUnconfirmedLogout = false;

  const channel =
    typeof globalThis.BroadcastChannel === 'function' ? new BroadcastChannel(channelName) : null;

  if (channel) {
    channel.onmessage = (messageEvent: MessageEvent<unknown>) => {
      const payload = messageEvent.data;
      if (!isValidBroadcastEvent(payload) || payload.senderTabId === tabId) {
        return;
      }
      for (const listener of listeners) {
        listener(payload);
      }
    };
  }

  const runWithSessionLock = <T>(operation: () => Promise<T>): Promise<T> => {
    const locks = globalThis.navigator?.locks;
    if (locks && typeof locks.request === 'function') {
      return locks.request(lockName, () => operation()) as Promise<T>;
    }
    const next = fallbackQueue.then(operation, operation);
    fallbackQueue = next.then(
      () => undefined,
      () => undefined,
    );
    return next;
  };

  const broadcast = (event: SessionBroadcastPayload) => {
    if (!channel) {
      return;
    }
    const fullEvent = { ...event, senderTabId: tabId } as SessionBroadcastEvent;
    channel.postMessage(fullEvent);
  };

  const subscribe = (listener: (event: SessionBroadcastEvent) => void): (() => void) => {
    listeners.add(listener);
    return () => {
      listeners.delete(listener);
    };
  };

  const hasUnconfirmedLogout = (): boolean => {
    try {
      const stored = globalThis.sessionStorage?.getItem(storageKey);
      if (stored === '1') {
        return true;
      }
    } catch {
      // Ignore storage access errors in restricted contexts
    }
    return memoryUnconfirmedLogout;
  };

  const setUnconfirmedLogout = (value: boolean): void => {
    memoryUnconfirmedLogout = value;
    try {
      if (value) {
        globalThis.sessionStorage?.setItem(storageKey, '1');
      } else {
        globalThis.sessionStorage?.removeItem(storageKey);
      }
    } catch {
      // Ignore storage access errors in restricted contexts
    }
  };

  const close = (): void => {
    listeners.clear();
    if (channel) {
      channel.close();
    }
  };

  return {
    tabId,
    runWithSessionLock,
    broadcast,
    subscribe,
    hasUnconfirmedLogout,
    setUnconfirmedLogout,
    close,
  };
}
