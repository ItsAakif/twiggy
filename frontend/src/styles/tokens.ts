// Brand palette, the TypeScript source of truth for the redesign. The CSS
// variables in tokens.css carry the same values; tokens.test.ts pins the brand
// hex in both files so the two cannot drift apart silently.
//
// primary is the vivid brand orange, reserved for identity fills and large
// marks. strong is the accessible orange for text and action fills on light
// surfaces (5.09:1 on white, WCAG AA).

export const BRAND = {
  primary: '#FC8019',
  strong: '#B84E00',
  onBrand: '#282C3F',
} as const;

export type BrandPalette = typeof BRAND;
