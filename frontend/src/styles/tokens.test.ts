import { describe, expect, it } from 'vitest';
import { BRAND } from './tokens';
import tokensCss from './tokens.css?raw';

// The brand hex is pinned in both the TypeScript source of truth and the CSS
// variables, so the two files cannot drift apart silently.
describe('design tokens', () => {
  it('pins the brand primary hex in the TS source of truth', () => {
    expect(BRAND.primary).toBe('#FC8019');
  });

  it('defines the same brand hexes as CSS variables', () => {
    expect(tokensCss).toMatch(/--brand:\s*#FC8019/);
    expect(tokensCss).toMatch(/--brand-strong:\s*#B84E00/);
    expect(tokensCss).toMatch(/--brand-soft:\s*#FECCA3/);
  });

  it('defines the redesign surface, text, radius and shadow variables', () => {
    const names = [
      '--surface',
      '--surface-muted',
      '--text',
      '--text-muted',
      '--radius-card',
      '--shadow-card',
    ];
    for (const name of names) {
      expect(tokensCss).toContain(`${name}:`);
    }
  });
});
