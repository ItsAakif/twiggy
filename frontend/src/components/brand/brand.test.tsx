// Brand identity tests: hygiene of the hand-authored SVG assets, the
// LogoMark / Wordmark / Mascot component contracts, and the favicon set.
// The artwork was authored as SVG and verified visually through headless
// Chrome renders at 16 to 256px before being transcribed into components.

import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import logoMarkRaw from '../../assets/brand/logo-mark.svg?raw';
import mascotApologeticRaw from '../../assets/brand/mascot-apologetic.svg?raw';
import mascotCelebratingRaw from '../../assets/brand/mascot-celebrating.svg?raw';
import mascotHappyRaw from '../../assets/brand/mascot-happy.svg?raw';
import mascotThinkingRaw from '../../assets/brand/mascot-thinking.svg?raw';
import { LogoMark, Mascot, Wordmark } from './index';

const EMOJI = /[\u{1F300}-\u{1FAFF}\u{2600}-\u{27BF}\u{2B00}-\u{2BFF}\u{FE0F}]/u;

describe('logo mark asset', () => {
  it('is a non-empty standalone SVG', () => {
    expect(logoMarkRaw.trim().startsWith('<svg')).toBe(true);
    expect(logoMarkRaw).toContain('</svg>');
    expect(logoMarkRaw.length).toBeGreaterThan(400);
  });

  it('carries no script, no external references, and no emoji', () => {
    expect(logoMarkRaw.toLowerCase()).not.toContain('<script');
    expect(logoMarkRaw).not.toContain('href="http');
    expect(logoMarkRaw).not.toContain("href='http");
    expect(logoMarkRaw).not.toContain('xlink:href');
    expect(EMOJI.test(logoMarkRaw)).toBe(false);
  });

  it('uses only the brand palette fills', () => {
    const hexes = logoMarkRaw.match(/#[0-9A-Fa-f]{6}/g) ?? [];
    const allowed = new Set(['#FC8019', '#B84E00', '#3E7D1F']);
    for (const hex of hexes) {
      expect(allowed.has(hex.toUpperCase())).toBe(true);
    }
    expect(hexes.length).toBeGreaterThanOrEqual(3);
  });
});

describe('LogoMark', () => {
  it('renders an inline svg at the given size, aria-hidden by default', () => {
    const html = renderToStaticMarkup(<LogoMark size={40} />);
    expect(html).toContain('<svg');
    expect(html).toContain('viewBox="0 0 64 64"');
    expect(html).toContain('width="40"');
    expect(html).toContain('height="40"');
    expect(html).toContain('aria-hidden="true"');
  });

  it('defaults to size 32', () => {
    const html = renderToStaticMarkup(<LogoMark />);
    expect(html).toContain('width="32"');
    expect(html).toContain('height="32"');
  });

  it('exposes an accessible name when a title is given', () => {
    const html = renderToStaticMarkup(<LogoMark title="Twiggy Genie" />);
    expect(html).not.toContain('aria-hidden="true"');
    expect(html).toContain('role="img"');
    expect(html).toContain('aria-label="Twiggy Genie"');
  });

  it('applies className for sizing', () => {
    const html = renderToStaticMarkup(<LogoMark className="h-8 w-8" />);
    expect(html).toContain('class="h-8 w-8"');
  });
});

describe('Wordmark', () => {
  it('renders Twiggy in the text-safe strong brand token', () => {
    const html = renderToStaticMarkup(<Wordmark />);
    expect(html).toContain('Twiggy');
    expect(html).not.toContain('Genie');
    expect(html).toContain('var(--brand-strong)');
    expect(html).not.toContain('#FC8019');
  });

  it('adds Genie in an orange-range gradient when withGenie is set', () => {
    const html = renderToStaticMarkup(<Wordmark withGenie />);
    expect(html).toContain('Twiggy');
    expect(html).toContain('Genie');
    expect(html).toContain('linear-gradient');
    expect(html).not.toContain('#FC8019');
  });
});

const MASCOT_RAW = [
  mascotHappyRaw,
  mascotThinkingRaw,
  mascotApologeticRaw,
  mascotCelebratingRaw,
];

const compact = (value: string): string =>
  value.replace(/<!--[\s\S]*?-->/g, '').replace(/\s+/g, ' ');

const commonPrefix = (a: string, b: string): number => {
  let i = 0;
  while (i < a.length && i < b.length && a[i] === b[i]) i += 1;
  return i;
};

describe('mascot assets', () => {
  it('ships four distinct, clean, non-empty SVGs', () => {
    for (const raw of MASCOT_RAW) {
      expect(raw.trim().startsWith('<svg')).toBe(true);
      expect(raw).toContain('</svg>');
      expect(raw.toLowerCase()).not.toContain('<script');
      expect(raw).not.toContain('href="http');
      expect(EMOJI.test(raw)).toBe(false);
    }
    expect(new Set(MASCOT_RAW).size).toBe(4);
  });

  it('shares one lamp body geometry across expressions', () => {
    for (const raw of MASCOT_RAW) {
      expect(raw).toContain('M46 36 C 34 36 25 44 21 56');
      expect(raw).toContain('M75 14 C 65 16 56 12 54 4');
    }
    // The shared prefix (body plus sprout) is long; only the face differs.
    const shared = commonPrefix(compact(mascotHappyRaw), compact(mascotCelebratingRaw));
    expect(shared).toBeGreaterThan(700);
  });
});

describe('Mascot', () => {
  const expressions = ['happy', 'thinking', 'apologetic', 'celebrating'] as const;

  it('renders distinct artwork per expression', () => {
    const htmls = expressions.map((expression) =>
      renderToStaticMarkup(<Mascot expression={expression} />),
    );
    expect(new Set(htmls).size).toBe(4);
  });

  it('defaults to the happy expression', () => {
    const implicit = renderToStaticMarkup(<Mascot />);
    const explicit = renderToStaticMarkup(<Mascot expression="happy" />);
    expect(implicit).toBe(explicit);
  });

  it('applies the size prop and defaults to 96', () => {
    const html = renderToStaticMarkup(<Mascot size={40} />);
    expect(html).toContain('viewBox="0 0 96 96"');
    expect(html).toContain('width="40"');
    expect(html).toContain('height="40"');
    expect(renderToStaticMarkup(<Mascot />)).toContain('width="96"');
  });

  it('is aria-hidden by default and named when a title is given', () => {
    expect(renderToStaticMarkup(<Mascot />)).toContain('aria-hidden="true"');
    const named = renderToStaticMarkup(
      <Mascot expression="thinking" title="Genie is thinking" />,
    );
    expect(named).not.toContain('aria-hidden="true"');
    expect(named).toContain('role="img"');
    expect(named).toContain('aria-label="Genie is thinking"');
  });

  it('applies className', () => {
    expect(renderToStaticMarkup(<Mascot className="avatar" />)).toContain(
      'class="avatar"',
    );
  });
});

describe('component artwork matches the standalone assets', () => {
  const pathData = (html: string): string[] =>
    (html.match(/d="([^"]+)"/g) ?? []).map((match) => match.slice(3, -1));

  it('LogoMark paths all appear in logo-mark.svg', () => {
    const html = renderToStaticMarkup(<LogoMark />);
    const asset = compact(logoMarkRaw);
    for (const d of pathData(html)) {
      expect(asset).toContain(compact(d));
    }
  });

  it('every mascot expression paths all appear in its asset file', () => {
    const assets: Record<string, string> = {
      happy: mascotHappyRaw,
      thinking: mascotThinkingRaw,
      apologetic: mascotApologeticRaw,
      celebrating: mascotCelebratingRaw,
    };
    for (const expression of ['happy', 'thinking', 'apologetic', 'celebrating'] as const) {
      const html = renderToStaticMarkup(<Mascot expression={expression} />);
      const asset = compact(assets[expression]);
      for (const d of pathData(html)) {
        expect(asset).toContain(compact(d));
      }
    }
  });
});

const repoFile = (relative: string): string =>
  fileURLToPath(new URL('../../../' + relative, import.meta.url));

describe('favicon set', () => {
  it('ships favicon.svg identical to the brand mark asset', () => {
    const favicon = readFileSync(repoFile('public/favicon.svg'), 'utf8');
    expect(favicon).toBe(logoMarkRaw);
  });

  it('ships a multi-size favicon.ico with a valid header', () => {
    const ico = readFileSync(repoFile('public/favicon.ico'));
    expect(ico.length).toBeGreaterThan(500);
    expect(ico.readUInt16LE(0)).toBe(0);
    expect(ico.readUInt16LE(2)).toBe(1);
    expect(ico.readUInt16LE(4)).toBeGreaterThanOrEqual(2);
    expect(ico[6]).toBe(16);
    expect(ico[7]).toBe(16);
    expect(ico.readUInt16LE(12)).toBe(32);
  });

  it('ships a 180x180 apple-touch-icon.png', () => {
    const png = readFileSync(repoFile('public/apple-touch-icon.png'));
    expect(png.slice(1, 4).toString()).toBe('PNG');
    expect(png.readUInt32BE(16)).toBe(180);
    expect(png.readUInt32BE(20)).toBe(180);
  });

  it('references the icons from index.html', () => {
    const html = readFileSync(repoFile('index.html'), 'utf8');
    expect(html).toContain('rel="icon"');
    expect(html).toContain('/favicon.svg');
    expect(html).toContain('/favicon.ico');
    expect(html).toContain('rel="apple-touch-icon"');
    expect(html).toContain('/apple-touch-icon.png');
  });
});
