// @vitest-environment jsdom
/* SuggestionChips tests: one chip per option, exact-label picks, untrusted
   model text rendered as literal text (no HTML injection), and the disabled
   state blocking clicks. Clicks go through HTMLElement.click() so the disabled
   semantics are the browser's own, not a synthetic dispatch. */

import { act, type ReactNode } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { SuggestionChips } from './SuggestionChips';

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

function render(element: ReactNode): void {
  act(() => {
    root.render(element);
  });
}

function chipButtons(): HTMLButtonElement[] {
  return Array.from(container.querySelectorAll('button'));
}

describe('SuggestionChips', () => {
  it('renders one chip per option', () => {
    render(<SuggestionChips options={['poha', 'idli', 'upma']} onPick={() => {}} />);
    const buttons = chipButtons();
    expect(buttons).toHaveLength(3);
    expect(buttons.map((button) => button.textContent)).toEqual(['poha', 'idli', 'upma']);
  });

  it('calls onPick with the exact option string when a chip is clicked', () => {
    const onPick = vi.fn();
    render(
      <SuggestionChips options={['Tadka Junction 29', 'Dosa House 41']} onPick={onPick} />,
    );
    const buttons = chipButtons();
    act(() => {
      buttons[1].click();
    });
    expect(onPick).toHaveBeenCalledTimes(1);
    expect(onPick).toHaveBeenCalledWith('Dosa House 41');
  });

  it('renders an untrusted label as literal text, never as HTML', () => {
    const label = '<img src=x onerror=alert(1)>';
    render(<SuggestionChips options={[label]} onPick={() => {}} />);
    expect(container.querySelector('img')).toBeNull();
    expect(container.textContent).toContain(label);
    expect(container.innerHTML).toContain('&lt;img src=x onerror=alert(1)&gt;');
  });

  it('blocks clicks while disabled', () => {
    const onPick = vi.fn();
    render(<SuggestionChips options={['poha', 'idli']} onPick={onPick} disabled />);
    const buttons = chipButtons();
    expect(buttons.every((button) => button.disabled)).toBe(true);
    act(() => {
      buttons[0].click();
    });
    expect(onPick).not.toHaveBeenCalled();
  });

  it('renders nothing when there are no options', () => {
    render(<SuggestionChips options={[]} onPick={() => {}} />);
    expect(chipButtons()).toHaveLength(0);
  });
});
