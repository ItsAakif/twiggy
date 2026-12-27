// @vitest-environment jsdom
/* UsageMeter pins: the meter shows the real accumulated conversation tokens
   against the model context window, and the plan caption from /api/health
   appears only when the health call succeeds. Chat state and the endpoints
   module are mocked; the ContextMeter itself is the real component. */

import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const chat = vi.hoisted(() => ({
  usageTotal: { input: 43200, output: 10800 },
}));

vi.mock('../../state/chat', () => ({
  useChat: () => ({ state: { usageTotal: chat.usageTotal } }),
}));

const health = vi.hoisted(() => ({ mock: vi.fn() }));

vi.mock('../../api/endpoints', () => ({
  systemApi: { health: () => health.mock() },
}));

import { UsageMeter } from './UsageMeter';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let container: HTMLDivElement;
let root: Root;

beforeEach(() => {
  chat.usageTotal = { input: 43200, output: 10800 };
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
  it('shows the accumulated conversation tokens against the context window', async () => {
    health.mock.mockReturnValue(new Promise(() => {}));
    await renderMeter();
    const toggle = container.querySelector('.context-meter__toggle');
    expect(toggle?.getAttribute('aria-label')).toContain('Context window');
    // 43,200 + 10,800 = 54,000 of the 1,048,576 token context window.
    expect(toggle?.getAttribute('aria-label')).toContain('54,000 of 1,048,576');
  });

  it('shows the free-tier caption when the health call succeeds', async () => {
    health.mock.mockResolvedValue({
      status: 'ok',
      db: 'up',
      version: '0.0.0',
      llm_provider: 'gemini',
      llm_model: 'gemini-3.5-flash-lite',
      llm_key_plan: 'free',
      llm_daily_free_cap: 500,
    });
    await renderMeter();
    expect(container.textContent).toContain('free tier · 500 AI calls/day');
  });

  it('omits the caption when the health call fails', async () => {
    health.mock.mockRejectedValue(new Error('offline'));
    await renderMeter();
    expect(container.textContent).not.toContain('AI calls/day');
    expect(container.querySelector('.context-meter__toggle')).not.toBeNull();
  });

  it('reflects zeroed totals before any message was sent', async () => {
    chat.usageTotal = { input: 0, output: 0 };
    health.mock.mockReturnValue(new Promise(() => {}));
    await renderMeter();
    const toggle = container.querySelector('.context-meter__toggle');
    expect(toggle?.getAttribute('aria-label')).toContain('0 of 1,048,576');
  });
});
