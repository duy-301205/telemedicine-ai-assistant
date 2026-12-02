export const READY_PAYLOAD = {
  status: 'ready',
} as const;

export const NOT_READY_PAYLOAD = {
  status: 'not_ready',
  code: 'DATABASE_UNAVAILABLE',
} as const;

export const INVALID_PAYLOADS = {
  wrongStatus: { status: 'ok' },
  extraPropertyOnReady: { status: 'ready', extra: true },
  missingCodeOnNotReady: { status: 'not_ready' },
  wrongCodeOnNotReady: { status: 'not_ready', code: 'UNKNOWN_ERROR' },
  extraPropertyOnNotReady: {
    status: 'not_ready',
    code: 'DATABASE_UNAVAILABLE',
    detail: 'leak',
  },
  nullValue: null,
} as const;
