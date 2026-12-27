// @vitest-environment jsdom
/* ContextMeter smoke pins for the React Bits copy-in: the toggle exposes the
   totals in its accessible name, expands and collapses, row clicks pin and
   unpin through onSelect, and the over-limit state is announced. motion is
   mocked as passthrough elements with a mutable reduced-motion flag so the
   component logic under test is the real thing. */

import { act, type ReactNode } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const motionState = vi.hoisted(() => ({ reduced: false }));

vi.mock('motion/react', () => ({
  motion: {
    div: (props: Record<string, unknown>) => {
      const { children, initial, animate, transition, ...rest } = props as
        Record<string, unknown> & { children?: ReactNode };
      return <div {...rest}>{children}</div>;
    },
    span: (props: Record<string, unknown>) => {
      const { children, initial, animate, transition, ...rest } = props as
        Record<string, unknown> & { children?: ReactNode };
      return <span {...rest}>{children}</span>;
    },
    line: (props: Record<string, unknown>) => {
      const { initial, animate, transition, ...rest } = props;
      return <line {...rest} />;
    },
    button: (props: Record<string, unknown>) => {
      const { children, initial, animate, transition, ...rest } = props as
        Record<string, unknown> & { children?: ReactNode };
      return <button {...rest}>{children}</button>;
    },
  },
  useReducedMotion: () => motionState.reduced,
}));

import ContextMeter from './ContextMeter';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const ITEMS = [
  { label: 'Input', tokens: 43200, color: '#FC8019' },
  { label: 'Output', tokens: 10800, color: '#B84E00' },
];

let container: HTMLDivElement;
let root: Root;

beforeEach(() => {
  motionState.reduced = false;
  container = document.createElement('div');
  document.body.appendChild(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
});

function renderMeter(props: Record<string, unknown> = {}): void {
  act(() => {
    root.render(
      <ContextMeter
        title="Context window"
        limit={128000}
        items={ITEMS}
        {...props}
      />,
    );
  });
}

function toggle(): HTMLButtonElement {
  const button = container.querySelector('.context-meter__toggle');
  if (!(button instanceof HTMLButtonElement)) {
    throw new Error('toggle not found');
  }
  return button;
}

function click(element: Element): void {
  act(() => {
    element.dispatchEvent(new MouseEvent('click', { bubbles: true }));
  });
}

describe('ContextMeter', () => {
  it('names the totals in the toggle accessible name', () => {
    renderMeter();
    const label = toggle().getAttribute('aria-label') ?? '';
    expect(label).toContain('Context window');
    expect(label).toContain('54,000 of 128,000 tokens used');
    expect(toggle().getAttribute('aria-expanded')).toBe('false');
  });

  it('expands and collapses through the toggle', () => {
    renderMeter();
    click(toggle());
    expect(toggle().getAttribute('aria-expanded')).toBe('true');
    click(toggle());
    expect(toggle().getAttribute('aria-expanded')).toBe('false');
  });

  it('pins and unpins a row through onSelect', () => {
    const selected: unknown[] = [];
    renderMeter({ onSelect: (item: unknown) => selected.push(item) });
    click(toggle());
    const rows = Array.from(
      container.querySelectorAll('.context-meter__row'),
    ) as HTMLButtonElement[];
    expect(rows.length).toBe(2);
    click(rows[0]);
    expect(selected[0]).toEqual(ITEMS[0]);
    expect(rows[0].getAttribute('aria-pressed')).toBe('true');
    click(rows[0]);
    expect(selected[1]).toBeNull();
  });

  it('announces the over-limit state when the total exceeds the limit', () => {
    renderMeter({
      limit: 1000,
      items: [{ label: 'Input', tokens: 5000, color: '#FC8019' }],
    });
    expect(toggle().getAttribute('aria-label')).toContain('over limit');
  });

  it('names a custom unit in the accessible name', () => {
    renderMeter({ unit: 'calls', limit: 500, items: [{ label: 'Used', tokens: 123 }] });
    expect(toggle().getAttribute('aria-label')).toContain('123 of 500 calls used');
  });

  it('renders under reduced motion without animations', () => {
    motionState.reduced = true;
    renderMeter();
    expect(toggle().getAttribute('aria-label')).toContain('54,000 of 128,000');
    click(toggle());
    expect(toggle().getAttribute('aria-expanded')).toBe('true');
  });
});
