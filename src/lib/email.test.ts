import { afterEach, describe, expect, it, vi } from 'vitest';

const { getSessionMock } = vi.hoisted(() => ({
  getSessionMock: vi.fn(),
}));

vi.mock('./supabase', () => ({
  supabase: {
    auth: {
      getSession: getSessionMock,
    },
  },
}));

import { sendEmail } from './email';

describe('sendEmail', () => {
  afterEach(() => {
    vi.restoreAllMocks();
    getSessionMock.mockReset();
  });

  it('attaches the Supabase Bearer token when an authenticated session exists', async () => {
    getSessionMock.mockResolvedValue({
      data: { session: { access_token: 'sb-jwt-test-token' } },
    });
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      new Response(
        JSON.stringify({ success: true, delivered_to: ['a@example.org'], message: 'Email sent.' }),
        { status: 200, headers: { 'Content-Type': 'application/json' } },
      ),
    );

    const res = await sendEmail({
      to: 'a@example.org',
      subject: 'Interview Notice',
      body: 'Please attend.',
    });

    expect(res.success).toBe(true);
    expect(fetchSpy).toHaveBeenCalledTimes(1);
    const [, init] = fetchSpy.mock.calls[0];
    expect((init?.headers as Record<string, string>)['Authorization']).toBe('Bearer sb-jwt-test-token');
  });

  it('omits Authorization header when no session token exists', async () => {
    getSessionMock.mockResolvedValue({ data: { session: null } });
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      new Response(JSON.stringify({ detail: 'Invalid authentication credentials' }), {
        status: 401,
        headers: { 'Content-Type': 'application/json' },
      }),
    );

    await expect(
      sendEmail({ to: 'a@example.org', subject: 'Notice', body: 'Hello' }),
    ).rejects.toThrow('Invalid authentication credentials');

    const [, init] = fetchSpy.mock.calls[0];
    expect((init?.headers as Record<string, string>)['Authorization']).toBeUndefined();
  });
});
