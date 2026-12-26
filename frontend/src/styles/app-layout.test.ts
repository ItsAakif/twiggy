// Layout regression tests for the foundation shell. The mobile bottom nav and
// the mobile cart sheet share the bottom edge of the viewport, so the sheet
// must keep its action buttons clear of the 56px nav. Reads app.css raw, the
// same pattern as tokens.test.ts.

import { describe, expect, it } from 'vitest';
import appCss from './app.css?raw';

// Extracts the body of every @media block for the given query by brace
// counting, so a rule is attributed to the block that actually contains it.
function mediaBodies(css: string, query: string): string[] {
  const bodies: string[] = [];
  const marker = `@media ${query} {`;
  let from = css.indexOf(marker);
  while (from !== -1) {
    let depth = 1;
    let cursor = from + marker.length;
    while (cursor < css.length && depth > 0) {
      if (css[cursor] === '{') {
        depth += 1;
      } else if (css[cursor] === '}') {
        depth -= 1;
      }
      cursor += 1;
    }
    bodies.push(css.slice(from + marker.length, cursor - 1));
    from = css.indexOf(marker, cursor);
  }
  return bodies;
}

// Extracts the body of the first plain rule for the given class selector.
function ruleBody(block: string, selector: string): string | null {
  const pattern = new RegExp(`\\.${selector}\\s*\\{([^}]*)\\}`);
  const match = block.match(pattern);
  return match ? match[1] : null;
}

describe('mobile bottom nav and cart sheet', () => {
  it('keeps the bottom nav 56px tall', () => {
    const nav = ruleBody(appCss, 'bottom-nav');
    expect(nav).not.toBeNull();
    expect(nav).toMatch(/height:\s*56px/);
  });

  it('pads the mobile cart sheet clear of the 56px bottom nav', () => {
    const mobile = mediaBodies(appCss, '(max-width: 767px)');
    const sheet = mobile
      .map((body) => ruleBody(body, 'cart-panel'))
      .find((body) => body !== null && /padding-bottom/.test(body));
    expect(sheet).toBeDefined();
    expect(sheet).toMatch(/padding-bottom:\s*calc\([^;]*56px[^;]*\)/);
    expect(sheet).toContain('env(safe-area-inset-bottom)');
  });
});
