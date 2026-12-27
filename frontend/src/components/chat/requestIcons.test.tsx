// @vitest-environment jsdom
/* Contract tests for the duotone request-card icons: every name renders a
   16-grid svg at the card size, decorative and hidden from assistive tech,
   colored through the brand tokens, and mask ids stay unique when the same
   icon renders twice on one page. */

import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import appCss from '../../styles/app.css?raw';
import { RequestIcon, type RequestIconName } from './requestIcons';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const NAMES: RequestIconName[] = ['gift', 'wallet', 'bowl', 'flame', 'leafOff'];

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

function render(names: RequestIconName[]): void {
  act(() => {
    root.render(
      <>
        {names.map((name, i) => (
          <RequestIcon key={`${name}-${i}`} name={name} />
        ))}
      </>,
    );
  });
}

describe('RequestIcon', () => {
  it('renders every icon as a decorative 16-grid svg at the card size', () => {
    render(NAMES);
    const svgs = container.querySelectorAll('svg');
    expect(svgs).toHaveLength(NAMES.length);
    for (const svg of Array.from(svgs)) {
      expect(svg.getAttribute('viewBox')).toBe('0 0 16 16');
      expect(svg.getAttribute('width')).toBe('20');
      expect(svg.getAttribute('height')).toBe('20');
      expect(svg.getAttribute('aria-hidden')).toBe('true');
      expect(svg.querySelector('path')).not.toBeNull();
    }
  });

  it('colors the artwork through the duotone classes bound to brand tokens', () => {
    render(NAMES);
    const html = container.innerHTML;
    expect(html).toContain('duotone-fill-a');
    expect(html).toContain('duotone-fill-b');
    expect(html).toContain('duotone-stroke-a');
    // No literal brand hex may sneak back into the component output.
    expect(html).not.toContain('#FC8019');
    expect(html).not.toContain('#FECCA3');
    // The classes must resolve to the brand tokens in the stylesheet.
    expect(appCss).toMatch(/\.duotone-fill-a\s*\{\s*fill:\s*var\(--brand\)/);
    expect(appCss).toMatch(/\.duotone-fill-b\s*\{\s*fill:\s*var\(--brand-soft\)/);
    expect(appCss).toMatch(/\.duotone-stroke-a\s*\{\s*stroke:\s*var\(--brand\)/);
  });

  it('scales with the size prop and defaults to 20', () => {
    act(() => {
      root.render(
        <>
          <RequestIcon name="gift" />
          <RequestIcon name="gift" size={32} />
        </>,
      );
    });
    const svgs = container.querySelectorAll('svg');
    expect(svgs[0].getAttribute('width')).toBe('20');
    expect(svgs[1].getAttribute('width')).toBe('32');
    expect(svgs[1].getAttribute('height')).toBe('32');
  });

  it('namespaces mask ids so repeated icons never collide', () => {
    render(['wallet', 'wallet', 'leafOff', 'leafOff']);
    const ids = Array.from(container.querySelectorAll('[id]')).map((el) =>
      el.getAttribute('id'),
    );
    expect(ids.length).toBeGreaterThan(0);
    expect(new Set(ids).size).toBe(ids.length);
    for (const el of Array.from(container.querySelectorAll('[mask]'))) {
      const ref = el.getAttribute('mask') ?? '';
      const id = ref.slice(ref.indexOf('#') + 1, ref.length - 1);
      expect(ids).toContain(id);
    }
  });
});
