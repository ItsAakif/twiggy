// @vitest-environment jsdom
/* BootWaitOverlay tests: the persona name and live timer render, the staged
   messages change honestly with elapsed time (no fake progress), and Cancel
   fires its callback. The overlay is a pure function of its props, so the
   staging is pinned by rendering at different elapsed values. */

import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { BootWaitOverlay } from './BootWaitOverlay';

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

function renderOverlay(elapsedSeconds: number, onCancel = () => {}): void {
  act(() => {
    root.render(
      <BootWaitOverlay
        elapsedSeconds={elapsedSeconds}
        personaName="Riya"
        onCancel={onCancel}
      />,
    );
  });
}

describe('BootWaitOverlay', () => {
  it('shows the persona name and the elapsed timer', () => {
    renderOverlay(12);
    const text = container.textContent ?? '';
    expect(text).toContain('Signing you in as Riya');
    expect(text).toContain('12s');
    expect(container.querySelector('[role="dialog"]')).not.toBeNull();
  });

  it('names the wait honestly at each stage', () => {
    renderOverlay(3);
    expect(container.textContent).toContain('Creating your practice account');

    renderOverlay(15);
    expect(container.textContent).toContain('Waking up the server');
    expect(container.textContent).toContain('up to a minute');

    renderOverlay(45);
    expect(container.textContent).toContain('Still waking up');
    expect(container.textContent).toContain('cold start is expected');
  });

  it('never shows a fabricated percentage', () => {
    renderOverlay(45);
    expect(container.textContent).not.toMatch(/%/);
  });

  it('fires onCancel from the Cancel button', () => {
    const onCancel = vi.fn();
    renderOverlay(20, onCancel);
    const cancel = Array.from(container.querySelectorAll('button')).find(
      (button) => button.textContent === 'Cancel',
    );
    expect(cancel).toBeDefined();
    act(() => {
      cancel?.dispatchEvent(new MouseEvent('click', { bubbles: true }));
    });
    expect(onCancel).toHaveBeenCalledTimes(1);
  });
});
