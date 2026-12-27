# React Bits copy-in license note

The components in this folder are copied from React Bits (reactbits.dev), the
open-source component library by David Haz. Upstream source:
https://github.com/DavidHDev/react-bits

Copied at commit 1eeb6f1 (2026-09-27), the last commit before the "React Bits
2.0" rework (commit 14330e6), so these are the classic single-file versions.

## License

MIT + Commons Clause License Condition v1.0, Copyright (c) 2026 David Haz.
The full upstream license text, reproduced from the repository LICENSE.md at
the same commit:

```
MIT + Commons Clause License Condition v1.0

Copyright (c) 2026 David Haz

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, and distribute the Software **as part of
an application, website, or product**, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

## Commons Clause Restriction

You may use this Software, including for any commercial purpose, **so long as
you do not sell, sublicense, or redistribute the components themselves-whether
alone, in a bundle, or as a ported version.**

## No Warranty

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## What was copied

- `BlurText.tsx` from `src/content/TextAnimations/BlurText/BlurText.jsx`
- `SpotlightCard.tsx` from `src/content/Components/SpotlightCard/SpotlightCard.jsx`
- `SpotlightCard.css` from `src/content/Components/SpotlightCard/SpotlightCard.css`
- `ContextMeter.tsx` and `ContextMeter.css`, the TypeScript + CSS variant of
  the React Bits ContextMeter component (source provided by the project owner
  from reactbits.dev; same upstream repository and the same MIT + Commons
  Clause license reproduced above)
- `Silk.tsx` and `Silk.css`, the TypeScript + CSS variant of the React Bits
  Silk WebGL background component (source provided by the project owner from
  reactbits.dev; same upstream repository and license)

## Changes made while copying in

- Both components converted from JSX to TSX with typed props.
- Import handling: the upstream code at this commit already imports from
  'motion/react' (the upstream repo switched from 'framer-motion' in its commit
  448c03d), which is the library this project already ships, so no import
  aliasing was needed and no new dependency was added.
- `BlurText.tsx`: added a guard for environments without IntersectionObserver
  (the text is treated as in view immediately), a prefers-reduced-motion branch
  that renders one static paragraph with the full text, and moved the
  per-segment will-change from an arbitrary Tailwind class to an inline style.
- `SpotlightCard.tsx` and `SpotlightCard.css`: colors patched from the upstream
  dark theme to this app's light tokens (surface fill, hairline border,
  brand-tint spotlight rgba(252, 128, 25, 0.12), a graphic glow and never
  text); the upstream 2rem padding removed so consumers own layout; mouse
  tracking skipped and the glow transition removed under
  prefers-reduced-motion.
- `ContextMeter.tsx`: the Hugeicons chevron (@hugeicons/react and
  @hugeicons/core-free-icons) replaced with an inline SVG arrow so no new
  dependency was added, matching how this project builds its own icons; the
  'use client' directive removed (this is a Vite SPA, not Next.js); authored
  lines wrapped to the project 100-character rule; a unit prop (default
  'tokens') added so the dial can meter daily calls. Component logic and
  markup are otherwise unmodified. `ContextMeter.css` is copied verbatim; the Twiggy
  wrapper passes brand tokens through the color and surfaceColor props.
- `Silk.tsx`: the 'use client' directive removed (Vite SPA, not Next.js);
  authored lines wrapped to the 100-character rule, with GLSL shader sources
  wrapped only at spaces (ordinary whitespace in GLSL, semantics unchanged;
  confirmed by a headless Chrome render check). Component logic unmodified.
  `Silk.css` is copied verbatim; the landing page passes brand colors through
  the color and sheenColor props.

The components are used inside this application only; they are not sold,
sublicensed, or redistributed on their own, per the Commons Clause.
