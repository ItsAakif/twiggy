// @vitest-environment jsdom
/* UsageMeter pins: the meter shows the deployment's own daily call tally from
   /api/health against the free-tier cap, the caption states the calls left,
   and nothing renders when no honest number is available. The endpoints module
   is mocked; the ContextMeter itself is the real component. */

import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const health = vi.hoisted(() => ({ mock: vi.fn() }));

vi.mock('../../api/endpoints', () => ({
  systemApi: { health: () => health.mock() },
}));

import { UsageMeter } from './UsageMeter';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const HEALTH_OK = {
  status: 'ok',
  db: 'up',
  version: '0.0.0',
  llm_provider: 'gemini',
  llm_model: 'gemini-3.5-flash-lite',
  llm_key_plan: 'free',
  llm_daily_free_cap: 500,
  llm_calls_today: 123,
};

let container: HTMLDivElement;
let root: Root;

beforeEach(() => {
  health.mock.mockReset();
  window.matchMedia = vi.fn().mockImplementation((query: string) => ({
    matches: false,
    media: query,
    onchange: null,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
    addListener: vi.fn(),
    removeListener: vi.fn(),
    dispatchEvent: vi.fn(),
  })) as unknown as typeof window.matchMedia;
  container = document.createElement('div');
  document.body.appendChild(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
});

async function renderMeter(): Promise<void> {
  await act(async () => {
    root.render(<UsageMeter />);
  });
}

describe('UsageMeter', () => {
  it('meters the daily calls used against the free-tier cap', async () => {
    health.mock.mockResolvedValue(HEALTH_OK);
    await renderMeter();
    const toggle = container.querySelector('.context-meter__toggle');
    expect(toggle?.getAttribute('aria-label')).toContain('Daily AI calls');
    expect(toggle?.getAttribute('aria-label')).toContain('123 of 500 calls used');
  });

  it('states the calls left for the day in the caption', async () => {
    health.mock.mockResolvedValue(HEALTH_OK);
    await renderMeter();
    expect(container.textContent).toContain('free tier · 377 of 500 calls left today');
    // The remaining row inside the meter uses the same unit.
    expect(container.textContent).toContain('377 calls');
  });

  it('clamps the calls left at zero when the cap is exceeded', async () => {
    health.mock.mockResolvedValue({ ...HEALTH_OK, llm_calls_today: 640 });
    await renderMeter();
    expect(container.textContent).toContain('0 of 500 calls left today');
    const toggle = container.querySelector('.context-meter__toggle');
    expect(toggle?.getAttribute('aria-label')).toContain('over limit');
  });

  it('renders nothing when the health call fails', async () => {
    health.mock.mockRejectedValue(new Error('offline'));
    await renderMeter();
    expect(container.textContent).toBe('');
    expect(container.querySelector('.context-meter__toggle')).toBeNull();
  });

  it('renders nothing when the tally is null on a degraded answer', async () => {
    health.mock.mockResolvedValue({ ...HEALTH_OK, llm_calls_today: null });
    await renderMeter();
    expect(container.querySelector('.context-meter__toggle')).toBeNull();
  });
});
