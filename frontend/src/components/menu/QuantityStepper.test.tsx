// @vitest-environment jsdom
/* QuantityStepper contract tests: the value renders between the buttons, clicks
   report the next value through onChange, and the buttons disable at min and
   max. */

import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { QuantityStepper } from './QuantityStepper';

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

interface StepperProps {
  value: number;
  onChange: (next: number) => void;
  min?: number;
  max?: number;
  itemName?: string;
}

function renderStepper(props: StepperProps): void {
  act(() => {
    root.render(<QuantityStepper {...props} />);
  });
}

function buttonByLabel(label: string): HTMLButtonElement {
  const found = Array.from(container.querySelectorAll('button')).find(
    (button) => button.getAttribute('aria-label') === label,
  );
  if (!(found instanceof HTMLButtonElement)) {
    throw new Error(`No button with aria-label ${label}`);
  }
  return found;
}

function click(element: HTMLElement): void {
  element.dispatchEvent(new MouseEvent('click', { bubbles: true }));
}

describe('QuantityStepper', () => {
  it('renders the value and reports the next value on click', () => {
    const onChange = vi.fn();
    renderStepper({ value: 2, onChange });
    expect(container.textContent).toContain('2');
    act(() => {
      click(buttonByLabel('Increase quantity'));
    });
    expect(onChange).toHaveBeenCalledWith(3);
    act(() => {
      click(buttonByLabel('Decrease quantity'));
    });
    expect(onChange).toHaveBeenCalledWith(1);
  });

  it('disables the minus button at min', () => {
    renderStepper({ value: 1, onChange: vi.fn(), min: 1 });
    expect(buttonByLabel('Decrease quantity').disabled).toBe(true);
    expect(buttonByLabel('Increase quantity').disabled).toBe(false);
  });

  it('disables the plus button at max', () => {
    renderStepper({ value: 5, onChange: vi.fn(), max: 5 });
    expect(buttonByLabel('Increase quantity').disabled).toBe(true);
    expect(buttonByLabel('Decrease quantity').disabled).toBe(false);
  });

  it('defaults min to 1 and leaves the plus unbounded without max', () => {
    renderStepper({ value: 1, onChange: vi.fn() });
    expect(buttonByLabel('Decrease quantity').disabled).toBe(true);
    expect(buttonByLabel('Increase quantity').disabled).toBe(false);
  });

  it('appends the item name to both button labels when itemName is given', () => {
    renderStepper({ value: 2, onChange: vi.fn(), itemName: 'Masala Dosa' });
    expect(buttonByLabel('Decrease quantity for Masala Dosa')).toBeInstanceOf(
      HTMLButtonElement,
    );
    expect(buttonByLabel('Increase quantity for Masala Dosa')).toBeInstanceOf(
      HTMLButtonElement,
    );
  });

  it('keeps the generic labels when itemName is absent', () => {
    renderStepper({ value: 2, onChange: vi.fn() });
    expect(buttonByLabel('Decrease quantity')).toBeInstanceOf(HTMLButtonElement);
    expect(buttonByLabel('Increase quantity')).toBeInstanceOf(HTMLButtonElement);
  });
});
