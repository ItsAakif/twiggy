// Illustration set tests for the redesign foundation: every scene is a local,
// non-empty SVG with no script or remote content, the single accent is the
// brand orange, the component renders an img with the given title, and the
// license note travels with the assets.

import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import authHeroRaw from '../assets/illustrations/auth-hero.svg?raw';
import browsingRaw from '../assets/illustrations/browsing.svg?raw';
import emptyCartRaw from '../assets/illustrations/empty-cart.svg?raw';
import emptyOrdersRaw from '../assets/illustrations/empty-orders.svg?raw';
import errorRaw from '../assets/illustrations/error.svg?raw';
import noResultsRaw from '../assets/illustrations/no-results.svg?raw';
import orderTrackingRaw from '../assets/illustrations/order-tracking.svg?raw';
import plateRaw from '../assets/illustrations/plate.svg?raw';
import successRaw from '../assets/illustrations/success.svg?raw';
import readmeRaw from '../assets/illustrations/README.md?raw';
import { Illustration, type IllustrationName } from './Illustration';

const SCENES: { name: IllustrationName; raw: string }[] = [
  { name: 'auth-hero', raw: authHeroRaw },
  { name: 'browsing', raw: browsingRaw },
  { name: 'empty-cart', raw: emptyCartRaw },
  { name: 'empty-orders', raw: emptyOrdersRaw },
  { name: 'error', raw: errorRaw },
  { name: 'no-results', raw: noResultsRaw },
  { name: 'order-tracking', raw: orderTrackingRaw },
  { name: 'success', raw: successRaw },
  { name: 'plate', raw: plateRaw },
];

describe('illustration assets', () => {
  it.each(SCENES)('$name is a non-empty local SVG', ({ raw }) => {
    expect(raw.trim().startsWith('<svg')).toBe(true);
    expect(raw).toContain('</svg>');
    expect(raw.length).toBeGreaterThan(500);
  });

  it.each(SCENES)('$name carries no script or remote reference', ({ raw }) => {
    expect(raw.toLowerCase()).not.toContain('<script');
    expect(raw).not.toContain('href="http');
    expect(raw).not.toContain("href='http");
  });

  it('uses the brand orange as the accent in every scene', () => {
    for (const { raw } of SCENES) {
      expect(raw.toUpperCase()).toContain('#FC8019');
    }
  });

  it('carries no secondary hues outside the brand family', () => {
    // unDraw ships each scene with secondary accent hues (pinks, yellows, a
    // green). The set was remapped to the brand family, so none of these may
    // survive. Neutral grays and darks are not hues and stay.
    const secondary = [
      '#FF6584',
      '#FF6884',
      '#FF7F8E',
      '#ED9DA0',
      '#FFB6B6',
      '#E7C4C3',
      '#9F616A',
      '#FFAB50',
      '#FFD77C',
      '#FFE09C',
      '#94CC79',
    ];
    for (const { name, raw } of SCENES) {
      for (const hex of secondary) {
        const message = `${name} still carries secondary hue ${hex}`;
        expect(raw.toUpperCase(), message).not.toContain(hex);
      }
    }
  });
});

describe('Illustration component', () => {
  it.each(SCENES)('renders $name as an img', ({ name }) => {
    const html = renderToStaticMarkup(<Illustration name={name} />);
    expect(html).toContain('<img');
    expect(html).toContain('src="');
  });

  it('renders the given title as the alt text', () => {
    const html = renderToStaticMarkup(
      <Illustration name="auth-hero" title="Order food illustration" />,
    );
    expect(html).toContain('alt="Order food illustration"');
  });

  it('renders an empty alt when no title is given, so it stays decorative', () => {
    const html = renderToStaticMarkup(<Illustration name="success" />);
    expect(html).toContain('alt=""');
  });
});

describe('license note', () => {
  it('ships a README with the source and the license', () => {
    expect(readmeRaw).toMatch(/licen[cs]e/i);
    expect(readmeRaw).toMatch(/undraw/i);
  });
});
