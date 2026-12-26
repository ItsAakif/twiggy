// @vitest-environment jsdom
/* Motion wrapper tests: FadeIn and Pressable must drop every animation prop
   when prefers-reduced-motion matches and keep them otherwise. motion/react
   is spied on so the branch is asserted directly instead of relying on jsdom
   animation frames; the library's own animation behavior is its contract. */

import { act, type ReactNode } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const spy = vi.hoisted(() => ({
  divProps: [] as Record<string, unknown>[],
  buttonProps: [] as Record<string, unknown>[],
}));

vi.mock('motion/react', () => ({
  motion: {
    div: (props: Record<string, unknown>) => {
      spy.divProps.push(props);
      const {
        children,
        initial,
        animate,
        exit,
        transition,
        variants,
        whileHover,
        whileTap,
        ...rest
      } = props as Record<string, unknown> & { children?: ReactNode };
      return <div {...rest}>{children}</div>;
    },
    button: (props: Record<string, unknown>) => {
      spy.buttonProps.push(props);
      const {
        children,
        initial,
        animate,
        exit,
        transition,
        variants,
        whileHover,
        whileTap,
        ...rest
      } = props as Record<string, unknown> & { children?: ReactNode };
      return <button {...rest}>{children}</button>;
    },
  },
}));

import { FadeIn, Pressable } from './Motion';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

function stubReducedMotion(reduced: boolean): void {
  window.matchMedia = vi.fn().mockImplementation((query: string) => ({
    matches: reduced && query.includes('prefers-reduced-motion'),
    media: query,
    onchange: null,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
    addListener: vi.fn(),
    removeListener: vi.fn(),
    dispatchEvent: vi.fn(),
  })) as unknown as typeof window.matchMedia;
}

let container: HTMLDivElement;
let root: Root;

beforeEach(() => {
  spy.divProps.length = 0;
  spy.buttonProps.length = 0;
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

function click(element: Element | null): void {
  act(() => {
    element?.dispatchEvent(new MouseEvent('click', { bubbles: true }));
  });
}

describe('FadeIn', () => {
  it('renders children without animation props when reduced motion is on', () => {
    stubReducedMotion(true);
    render(
      <FadeIn>
        <p>hello</p>
      </FadeIn>,
    );
    expect(container.textContent).toContain('hello');
    expect(spy.divProps).toHaveLength(0);
    expect(container.querySelector('div')?.getAttribute('style')).toBeNull();
  });

  it('passes animation props to motion when reduced motion is off', () => {
    stubReducedMotion(false);
    render(
      <FadeIn delay={0.1}>
        <p>hello</p>
      </FadeIn>,
    );
    expect(container.textContent).toContain('hello');
    expect(spy.divProps).toHaveLength(1);
    expect(spy.divProps[0]).toHaveProperty('initial');
    expect(spy.divProps[0]).toHaveProperty('animate');
    expect(spy.divProps[0]).toHaveProperty('transition');
  });
});

describe('Pressable', () => {
  it('renders a plain button without animation props when reduced motion is on', () => {
    stubReducedMotion(true);
    const onClick = vi.fn();
    render(
      <Pressable onClick={onClick} className="pad">
        Press
      </Pressable>,
    );
    const button = container.querySelector('button');
    expect(button?.textContent).toContain('Press');
    expect(button?.className).toContain('pad');
    expect(button?.getAttribute('style')).toBeNull();
    expect(spy.buttonProps).toHaveLength(0);
    click(button);
    expect(onClick).toHaveBeenCalledTimes(1);
  });

  it('passes gesture props to motion when reduced motion is off', () => {
    stubReducedMotion(false);
    const onClick = vi.fn();
    render(<Pressable onClick={onClick}>Press</Pressable>);
    expect(spy.buttonProps).toHaveLength(1);
    expect(spy.buttonProps[0]).toHaveProperty('whileTap');
    click(container.querySelector('button'));
    expect(onClick).toHaveBeenCalledTimes(1);
  });
});
