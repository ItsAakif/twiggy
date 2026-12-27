// @vitest-environment jsdom
/* Status page pins: the live rows render from the probed health and status
   answers, the MCP row is an active no-token probe that must see a 401, a
   probe that answers anything else is reported honestly instead of claimed
   as up, an unreachable API shows an error with a retry, and Refresh runs
   the probes again. The endpoints module and the global fetch (the MCP
   probe) are mocked; everything else is real. */

import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const mocks = vi.hoisted(() => ({
  health: vi.fn(),
  status: vi.fn(),
  fetch: vi.fn(),
  authStatus: 'anonymous' as string,
}));

vi.mock('../api/endpoints', () => ({
  systemApi: {
    health: mocks.health,
    status: mocks.status,
  },
}));

vi.mock('../state/auth', () => ({
  useAuth: () => ({ status: mocks.authStatus }),
}));

import { StatusView } from './StatusView';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const HEALTH = {
  status: 'ok',
  db: 'up',
  version: '0.1.0',
  llm_provider: 'gemini',
  llm_model: 'gemini-3.5-flash-lite',
  llm_key_plan: 'free',
  llm_daily_free_cap: 500,
  llm_calls_today: 23,
};

const STATUS = {
  status: 'ok',
  version: '0.1.0',
  server_started_at: '2026-12-27T00:45:34+00:00',
  database: { engine: 'PostgreSQL', status: 'up' },
  llm: {
    provider: 'gemini',
    model: 'gemini-3.5-flash-lite',
    key_plan: 'free',
    daily_free_cap: 500,
    calls_today: 23,
  },
  catalogue: {
    restaurants: 120,
    dishes: 3000,
    cities: ['Bengaluru', 'Chennai', 'Delhi', 'Hyderabad', 'Mumbai', 'Pune'],
  },
  mcp: {
    path: '/mcp',
    tools: [
      'search_restaurants',
      'get_menu',
      'add_to_cart',
      'view_cart',
      'preview_order',
      'place_order',
      'track_order',
      'cancel_order',
    ],
  },
  evals: {
    source: 'RESULTS_LAYER2.md',
    git_revision: '66175c5',
    finished_utc: '2026-12-26T11:22:28Z',
    intents_completed: 40,
    intents_passed: 40,
    task_success_rate: 100.0,
    constraint_violations: 0,
    latency_p50_ms: 4464,
    latency_p95_ms: 21096,
    avg_tool_calls: 3.05,
  },
};

let container: HTMLDivElement;
let root: Root;

beforeEach(() => {
  container = document.createElement('div');
  document.body.appendChild(container);
  root = createRoot(container);
  mocks.health.mockReset().mockResolvedValue(HEALTH);
  mocks.status.mockReset().mockResolvedValue(STATUS);
  mocks.fetch.mockReset().mockResolvedValue({ status: 401 });
  mocks.authStatus = 'anonymous';
  window.history.replaceState(null, '', '/status');
  vi.stubGlobal('fetch', mocks.fetch);
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
  vi.unstubAllGlobals();
  window.history.replaceState(null, '', '/');
});

async function renderStatus(): Promise<void> {
  await act(async () => {
    root.render(<StatusView />);
  });
}

async function clickBack(): Promise<void> {
  const back = Array.from(container.querySelectorAll('button')).find((button) =>
    button.textContent?.includes('Back'),
  );
  expect(back).toBeDefined();
  await act(async () => {
    back?.dispatchEvent(new MouseEvent('click', { bubbles: true }));
  });
}

describe('StatusView', () => {
  it('renders every live row from the probed answers', async () => {
    await renderStatus();
    const text = container.textContent ?? '';
    expect(text).toContain('Status');
    expect(text).toContain('Server up since');
    expect(text).toContain('API');
    expect(text).toContain('up · ');
    expect(text).toContain('ms from your browser');
    expect(text).toContain('Database');
    expect(text).toContain('PostgreSQL · up');
    expect(text).toContain('MCP endpoint');
    expect(text).toContain('refuses calls without a token (401)');
    expect(text).toContain('MCP tools');
    expect(text).toContain('search_restaurants');
    expect(text).toContain('cancel_order');
    expect(text).toContain('Genie');
    expect(text).toContain('LLM: gemini · gemini-3.5-flash-lite');
    expect(text).toContain('23/500 requests today');
    expect(text).toContain('Catalogue');
    expect(text).toContain('120 restaurants, 3000 dishes in Bengaluru');
    expect(text).toContain('Last eval run');
    expect(text).toContain('40/40 task success');
    expect(text).toContain('0 safety violations');
    expect(text).toContain('p50 4464 ms / p95 21096 ms');
    expect(text).toContain('commit 66175c5');
  });

  it('probes the MCP endpoint with no token and expects the 401 refusal', async () => {
    await renderStatus();
    expect(mocks.fetch).toHaveBeenCalledWith(
      expect.stringContaining('/mcp'),
      expect.objectContaining({ method: 'POST' }),
    );
    // The probe must not carry an Authorization header: it proves the refusal.
    const init = mocks.fetch.mock.calls[0][1] as { headers?: Record<string, string> };
    expect(JSON.stringify(init.headers ?? {})).not.toContain('Authorization');
  });

  it('reports honestly when the no-token probe is not refused', async () => {
    mocks.fetch.mockResolvedValue({ status: 200 });
    await renderStatus();
    const text = container.textContent ?? '';
    expect(text).toContain('expected a 401 refusal without a token, got HTTP 200');
    expect(text).not.toContain('refuses calls without a token (401) ·');
  });

  it('shows an error with a retry when the API does not answer', async () => {
    mocks.health.mockRejectedValue(new Error('network down'));
    mocks.status.mockRejectedValue(new Error('network down'));
    await renderStatus();
    const alert = container.querySelector('[role="alert"]');
    expect(alert?.textContent).toContain('The API did not answer');
    const retry = Array.from(container.querySelectorAll('button')).find(
      (button) => button.textContent === 'Try again',
    );
    expect(retry).toBeDefined();
  });

  it('runs the probes again on Refresh', async () => {
    await renderStatus();
    expect(mocks.health).toHaveBeenCalledTimes(1);
    const refresh = Array.from(container.querySelectorAll('button')).find(
      (button) => button.textContent === 'Refresh',
    );
    expect(refresh).toBeDefined();
    await act(async () => {
      refresh?.dispatchEvent(new MouseEvent('click', { bubbles: true }));
    });
    expect(mocks.health).toHaveBeenCalledTimes(2);
    expect(mocks.status).toHaveBeenCalledTimes(2);
  });

  it('goes back to the page that linked here', async () => {
    window.history.replaceState({ from: '/app' }, '', '/status');
    mocks.authStatus = 'authenticated';
    await renderStatus();
    await clickBack();
    expect(window.location.pathname).toBe('/app');
  });

  it('falls back to the landing page for a direct anonymous visit', async () => {
    await renderStatus();
    await clickBack();
    expect(window.location.pathname).toBe('/');
  });

  it('falls back to the app for a direct visit while signed in', async () => {
    mocks.authStatus = 'authenticated';
    await renderStatus();
    await clickBack();
    expect(window.location.pathname).toBe('/app');
  });
});
