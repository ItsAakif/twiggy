// @vitest-environment jsdom
/* FilterSheet focus contract: opening the sheet moves focus into the dialog,
   and closing it (Escape or overlay click) returns focus to the element that
   held focus before the sheet opened, which is the Filters trigger in the
   browse view. A real click focuses the trigger first; jsdom does not, so the
   tests focus it by hand to model the browser. */

import { act, useState } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { FilterSheet } from './FilterSheet';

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
});

function Harness() {
  const [open, setOpen] = useState(false);
  return (
    <div>
      <button type="button" onClick={() => setOpen(true)}>
        Filters
      </button>
      <FilterSheet open={open} onClose={() => setOpen(false)}>
        <p>sheet body</p>
      </FilterSheet>
    </div>
  );
}

function trigger(): HTMLButtonElement {
  const found = Array.from(container.querySelectorAll('button')).find(
    (button) => (button.textContent ?? '').trim() === 'Filters',
  );
  if (!(found instanceof HTMLButtonElement)) {
    throw new Error('trigger button not found');
  }
  return found;
}

function dialog(): HTMLElement {
  const found = container.querySelector('[role="dialog"]');
  if (!(found instanceof HTMLElement)) {
    throw new Error('dialog not found');
  }
  return found;
}

async function renderHarness(): Promise<void> {
  await act(async () => {
    root.render(<Harness />);
  });
}

async function openSheet(): Promise<void> {
  trigger().focus();
  await act(async () => {
    trigger().dispatchEvent(new MouseEvent('click', { bubbles: true }));
  });
}

describe('FilterSheet focus', () => {
  it('moves focus into the dialog when the sheet opens', async () => {
    await renderHarness();
    await openSheet();
    expect(document.activeElement).toBe(dialog());
  });

  it('returns focus to the trigger when Escape closes the sheet', async () => {
    await renderHarness();
    await openSheet();
    // Focus must actually move into the dialog first, otherwise the restore
    // assertion below would pass vacuously on an implementation that never
    // moves focus at all.
    expect(document.activeElement).toBe(dialog());
    await act(async () => {
      window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }));
    });
    expect(container.querySelector('[role="dialog"]')).toBeNull();
    expect(document.activeElement).toBe(trigger());
  });

  it('returns focus to the trigger when the overlay is clicked', async () => {
    await renderHarness();
    await openSheet();
    expect(document.activeElement).toBe(dialog());
    const overlay = container.querySelector('[aria-label="Close filters"]');
    expect(overlay).not.toBeNull();
    await act(async () => {
      overlay?.dispatchEvent(new MouseEvent('click', { bubbles: true }));
    });
    expect(container.querySelector('[role="dialog"]')).toBeNull();
    expect(document.activeElement).toBe(trigger());
  });
});
