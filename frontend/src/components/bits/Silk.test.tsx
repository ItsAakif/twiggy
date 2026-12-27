// @vitest-environment jsdom
/* Silk renders a decorative WebGL canvas. jsdom has no WebGL2 context, so the
   component must degrade to an inert container plus canvas without throwing;
   these tests pin that degradation and the className/style pass-through. */

import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import Silk from './Silk';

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

describe('Silk without WebGL', () => {
  it('renders the container and an aria-hidden canvas', () => {
    act(() => {
      root.render(<Silk />);
    });
    const wrap = container.querySelector('.silk-container');
    expect(wrap).not.toBeNull();
    const canvas = container.querySelector('canvas.silk-canvas');
    expect(canvas).not.toBeNull();
    expect(canvas?.getAttribute('aria-hidden')).toBe('true');
  });

  it('applies className and style to the container', () => {
    act(() => {
      root.render(
        <Silk className="landing-silk" style={{ opacity: 0.5 }} lightMode color="#F5D9BC" />,
      );
    });
    const wrap = container.querySelector('.silk-container') as HTMLElement;
    expect(wrap.className).toContain('landing-silk');
    expect(wrap.style.opacity).toBe('0.5');
  });
});
