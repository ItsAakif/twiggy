// @vitest-environment jsdom
// Router pins: navigate pushes the path and notifies listeners, usePath follows
// popstate (back/forward buttons), and currentPath is stable across reads.

import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { currentPath, navigate, usePath } from './router';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let container: HTMLDivElement;
let root: Root;

beforeEach(() => {
  window.history.replaceState({}, '', '/');
  container = document.createElement('div');
  document.body.appendChild(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
  window.history.replaceState({}, '', '/');
});

function PathProbe() {
  const path = usePath();
  return <p>{path}</p>;
}

describe('router', () => {
  it('navigates by pushing the path and notifying listeners', async () => {
    await act(async () => {
      root.render(<PathProbe />);
    });
    expect(container.textContent).toBe('/');
    act(() => navigate('/auth'));
    expect(currentPath()).toBe('/auth');
    expect(container.textContent).toBe('/auth');
  });

  it('follows popstate events, as back and forward buttons fire them', async () => {
    await act(async () => {
      root.render(<PathProbe />);
    });
    act(() => navigate('/app'));
    expect(container.textContent).toBe('/app');
    // jsdom does not traverse session history on history.back(), so the
    // popstate event a browser would fire is dispatched directly here.
    act(() => {
      window.history.replaceState({}, '', '/');
      window.dispatchEvent(new Event('popstate'));
    });
    expect(container.textContent).toBe('/');
  });

  it('keeps the current path when navigating to the same path', () => {
    navigate('/auth');
    navigate('/auth');
    expect(currentPath()).toBe('/auth');
    expect(window.history.length).toBeGreaterThan(0);
  });
});
