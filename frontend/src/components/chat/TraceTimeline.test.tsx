// @vitest-environment jsdom
/* TraceTimeline tests: one step per trace event with the tool name and the
   status word, entries expand and collapse to show the existing brief text,
   the inline icon differs per tool type, the running status shows while a
   tool runs, and an empty event list renders nothing. The section keeps the
   aria-label "Tool call trace" that the ChatView tests pin. */

import { act, type ReactElement } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { ToolTraceEntry } from '../../state/chatReducer';
import { TraceTimeline } from './TraceTimeline';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let container: HTMLDivElement;
let root: Root;

beforeEach(() => {
  container = document.createElement('div');
  document.body.appendChild(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
  vi.clearAllMocks();
});

async function render(node: ReactElement): Promise<void> {
  await act(async () => {
    root.render(node);
  });
}

function entry(overrides: Partial<ToolTraceEntry> = {}): ToolTraceEntry {
  return {
    toolCallId: 'tc1',
    name: 'search_restaurants',
    status: 'ok',
    summary: 'Searched 24 restaurants',
    durationMs: 1200,
    errorCode: null,
    resultBrief: 'Found dosa places',
    args: { q: 'dosa' },
    ...overrides,
  };
}

function buttonWithText(text: string): HTMLButtonElement {
  const button = Array.from(container.querySelectorAll('button')).find(
    (candidate) => candidate.textContent?.includes(text),
  );
  if (!button) {
    throw new Error(`missing button ${text}`);
  }
  return button;
}

describe('TraceTimeline', () => {
  it('renders nothing when there are no events', async () => {
    await render(<TraceTimeline events={[]} />);
    expect(container.querySelector('section')).toBeNull();
  });

  it('renders one step per event with the summary and the status word', async () => {
    await render(
      <TraceTimeline
        events={[
          entry(),
          entry({
            toolCallId: 'tc2',
            name: 'add_to_cart',
            summary: 'Added Masala Dosa to cart',
          }),
        ]}
      />,
    );
    const section = container.querySelector('[aria-label="Tool call trace"]');
    expect(section).not.toBeNull();
    expect(container.querySelectorAll('li').length).toBe(2);
    expect(section?.textContent).toContain('Searched 24 restaurants');
    expect(section?.textContent).toContain('Added Masala Dosa to cart');
    expect(section?.textContent).toContain('done');
  });

  it('expands and collapses an entry to show the brief text', async () => {
    await render(<TraceTimeline events={[entry()]} />);
    const button = buttonWithText('Searched 24 restaurants');
    expect(button.getAttribute('aria-expanded')).toBe('false');
    expect(container.textContent).not.toContain('Found dosa places');
    await act(async () => {
      button.click();
    });
    expect(button.getAttribute('aria-expanded')).toBe('true');
    expect(container.textContent).toContain('Tool: search_restaurants');
    expect(container.textContent).toContain('Found dosa places');
    await act(async () => {
      button.click();
    });
    expect(button.getAttribute('aria-expanded')).toBe('false');
    expect(container.textContent).not.toContain('Found dosa places');
  });

  it('uses a different inline icon per tool type', async () => {
    await render(
      <TraceTimeline
        events={[
          entry(),
          entry({ toolCallId: 'tc2', name: 'search_restaurants' }),
          entry({ toolCallId: 'tc3', name: 'cancel_order' }),
        ]}
      />,
    );
    const icons = Array.from(container.querySelectorAll('li svg')).map(
      (svg) => svg.innerHTML,
    );
    expect(icons.length).toBe(3);
    expect(icons[0]).toBe(icons[1]);
    expect(icons[0]).not.toBe(icons[2]);
  });

  it('shows the running status word while a tool runs', async () => {
    await render(
      <TraceTimeline events={[entry({ status: 'running', summary: null })]} />,
    );
    const section = container.querySelector('[aria-label="Tool call trace"]');
    expect(section?.textContent).toContain('running');
    // With no summary yet, the tool name carries the row.
    expect(section?.textContent).toContain('search_restaurants');
  });
});
