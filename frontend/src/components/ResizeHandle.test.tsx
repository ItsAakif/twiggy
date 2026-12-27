// @vitest-environment jsdom
/* Contract tests for the drag divider: accessible separator semantics, arrow
   key steps with the direction flip, clamping at both ends, pointer drag with
   commit on release, and the localStorage width helpers including their
   non-browser and out-of-range fallbacks. */

import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ResizeHandle, storedWidth, storeWidth } from './ResizeHandle';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let container: HTMLDivElement;
let root: Root;

beforeEach(() => {
  container = document.createElement('div');
  document.body.appendChild(container);
  root = createRoot(container);
  window.localStorage.clear();
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
});

interface RenderOptions {
  value?: number;
  min?: number;
  max?: number;
  step?: number;
  direction?: 1 | -1;
  onChange?: (value: number) => void;
  onCommit?: (value: number) => void;
}

function renderHandle(options: RenderOptions = {}): {
  onChange: (value: number) => void;
  onCommit: (value: number) => void;
} {
  const onChange = options.onChange ?? vi.fn();
  const onCommit = options.onCommit ?? vi.fn();
  act(() => {
    root.render(
      <ResizeHandle
        value={options.value ?? 240}
        min={options.min ?? 200}
        max={options.max ?? 360}
        step={options.step}
        direction={options.direction}
        onChange={onChange}
        onCommit={onCommit}
        label="Resize sidebar"
      />,
    );
  });
  return { onChange, onCommit };
}

function separator(): HTMLElement {
  const el = container.querySelector('[role="separator"]');
  expect(el).not.toBeNull();
  return el as HTMLElement;
}

function key(keyName: string): void {
  act(() => {
    separator().dispatchEvent(
      new KeyboardEvent('keydown', { key: keyName, bubbles: true }),
    );
  });
}

describe('ResizeHandle semantics', () => {
  it('renders an accessible vertical separator with the current value', () => {
    renderHandle({ value: 240, min: 200, max: 360 });
    const el = separator();
    expect(el.getAttribute('aria-orientation')).toBe('vertical');
    expect(el.getAttribute('aria-label')).toBe('Resize sidebar');
    expect(el.getAttribute('aria-valuenow')).toBe('240');
    expect(el.getAttribute('aria-valuemin')).toBe('200');
    expect(el.getAttribute('aria-valuemax')).toBe('360');
    expect(el.tabIndex).toBe(0);
  });

  it('steps with arrow keys and commits each step', () => {
    const { onChange, onCommit } = renderHandle({ value: 240, step: 16 });
    key('ArrowRight');
    expect(onChange).toHaveBeenLastCalledWith(256);
    expect(onCommit).toHaveBeenLastCalledWith(256);
    key('ArrowLeft');
    expect(onChange).toHaveBeenLastCalledWith(224);
  });

  it('flips the arrow direction for a left-edge handle', () => {
    const { onChange } = renderHandle({
      value: 380,
      min: 300,
      max: 560,
      direction: -1,
      step: 16,
    });
    key('ArrowRight');
    expect(onChange).toHaveBeenLastCalledWith(364);
    key('ArrowLeft');
    expect(onChange).toHaveBeenLastCalledWith(396);
  });

  it('clamps at min and max', () => {
    const { onChange } = renderHandle({ value: 200, min: 200, max: 360, step: 16 });
    key('ArrowLeft');
    expect(onChange).toHaveBeenLastCalledWith(200);
    const wide = renderHandle({ value: 360, min: 200, max: 360, step: 16 });
    key('ArrowRight');
    expect(wide.onChange).toHaveBeenLastCalledWith(360);
  });

  it('ignores keys that are not arrows', () => {
    const { onChange, onCommit } = renderHandle();
    key('Enter');
    key('Tab');
    expect(onChange).not.toHaveBeenCalled();
    expect(onCommit).not.toHaveBeenCalled();
  });
});

describe('ResizeHandle pointer drag', () => {
  it('drags with the pointer and commits the final value on release', () => {
    const { onChange, onCommit } = renderHandle({ value: 240 });
    const el = separator();
    act(() => {
      el.dispatchEvent(
        new MouseEvent('pointerdown', { bubbles: true, clientX: 300 }),
      );
    });
    act(() => {
      window.dispatchEvent(new MouseEvent('pointermove', { clientX: 340 }));
    });
    expect(onChange).toHaveBeenLastCalledWith(280);
    expect(onCommit).not.toHaveBeenCalled();
    act(() => {
      window.dispatchEvent(new MouseEvent('pointerup', { clientX: 360 }));
    });
    expect(onChange).toHaveBeenLastCalledWith(300);
    expect(onCommit).toHaveBeenLastCalledWith(300);
  });

  it('flips the drag axis when direction is -1', () => {
    const { onChange } = renderHandle({
      value: 380,
      min: 300,
      max: 560,
      direction: -1,
    });
    act(() => {
      separator().dispatchEvent(
        new MouseEvent('pointerdown', { bubbles: true, clientX: 500 }),
      );
    });
    act(() => {
      window.dispatchEvent(new MouseEvent('pointermove', { clientX: 460 }));
    });
    // Moving left by 40 with direction -1 grows the left-edge panel by 40.
    expect(onChange).toHaveBeenLastCalledWith(420);
  });

  it('clamps drag deltas at the bounds', () => {
    const { onChange, onCommit } = renderHandle({ value: 240, min: 200, max: 360 });
    act(() => {
      separator().dispatchEvent(
        new MouseEvent('pointerdown', { bubbles: true, clientX: 0 }),
      );
    });
    act(() => {
      window.dispatchEvent(new MouseEvent('pointermove', { clientX: 10000 }));
    });
    expect(onChange).toHaveBeenLastCalledWith(360);
    act(() => {
      window.dispatchEvent(new MouseEvent('pointerup', { clientX: -10000 }));
    });
    expect(onCommit).toHaveBeenLastCalledWith(200);
  });
});

describe('storedWidth and storeWidth', () => {
  it('roundtrips a stored width', () => {
    storeWidth('twiggy.test', 280);
    expect(storedWidth('twiggy.test', 240, 200, 360)).toBe(280);
  });

  it('falls back when nothing is stored or the value is out of range', () => {
    expect(storedWidth('twiggy.missing', 240, 200, 360)).toBe(240);
    storeWidth('twiggy.test', 500);
    expect(storedWidth('twiggy.test', 240, 200, 360)).toBe(240);
    storeWidth('twiggy.test', 100);
    expect(storedWidth('twiggy.test', 240, 200, 360)).toBe(240);
    window.localStorage.setItem('twiggy.test', 'not-a-number');
    expect(storedWidth('twiggy.test', 240, 200, 360)).toBe(240);
  });

  it('survives blocked storage without throwing', () => {
    const get = vi
      .spyOn(Storage.prototype, 'getItem')
      .mockImplementation(() => {
        throw new Error('blocked');
      });
    const set = vi
      .spyOn(Storage.prototype, 'setItem')
      .mockImplementation(() => {
        throw new Error('blocked');
      });
    expect(storedWidth('twiggy.test', 240, 200, 360)).toBe(240);
    expect(() => storeWidth('twiggy.test', 280)).not.toThrow();
    get.mockRestore();
    set.mockRestore();
  });
});
