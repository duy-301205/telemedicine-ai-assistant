import { act, render, waitFor } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import type { ZoomParticipantJoin } from './api';
import { ZoomMeetingPanel, type ZoomEmbeddedModule } from './ZoomMeetingPanel';

it('does not destroy the current client when an earlier case finishes importing Zoom', async () => {
  let finishImport!: (module: ZoomEmbeddedModule) => void;
  const staleImport = new Promise<ZoomEmbeddedModule>((resolve) => {
    finishImport = resolve;
  });
  const client = {
    init: vi.fn().mockResolvedValue(undefined),
    join: vi.fn().mockResolvedValue(undefined),
  };
  const sdk = { createClient: vi.fn(() => client), destroyClient: vi.fn() };
  const loadZoomSdk = vi.fn().mockReturnValueOnce(staleImport).mockResolvedValue(sdk);
  const embeddedConfig: ZoomParticipantJoin = {
    mode: 'EMBEDDED',
    actorRole: 'PARTICIPANT',
    meetingNumber: '123456789',
    signature: 'synthetic',
    passcode: '',
    displayName: 'Synthetic doctor',
    expiresAt: '2027-01-01T00:00:00Z',
  };
  const props = {
    consultationId: 'consultation',
    sessionId: 'session',
    active: true,
    embeddedConfig,
    linkConfig: null,
    onRequestEmbedded: vi.fn(),
    onRequestFallbackLink: vi.fn(),
    loadZoomSdk,
  };
  const { rerender, unmount } = render(<ZoomMeetingPanel {...props} caseId="first" />);
  rerender(<ZoomMeetingPanel {...props} caseId="second" />);
  await waitFor(() => expect(client.join).toHaveBeenCalledOnce());
  await act(async () => finishImport(sdk));
  expect(sdk.createClient).toHaveBeenCalledOnce();
  expect(sdk.destroyClient).not.toHaveBeenCalled();
  unmount();
  expect(sdk.destroyClient).toHaveBeenCalledOnce();
});
