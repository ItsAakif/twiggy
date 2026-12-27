# Twiggy brand assets

Hand-authored SVG brand identity for Twiggy Genie: a genie lamp with a leafy
twig sprouting from its spout, tying both names together. No emoji, no stock
artwork; every shape is hand-written path data.

## Palette

| Hex | Role |
| --- | --- |
| `#FC8019` | Identity fill (graphics only, never text: 2.55:1 on white) |
| `#B84E00` | Depth and text-bearing use (5.09:1 on white) |
| `#3E7D1F` | Leaf accent, the single secondary hue (sprout leaves and stem) |
| `#282C3F` | Ink for the mascot face (eyes, brows, mouths) |
| `#FDF0E7` | Brand tint (mascot bandage, apple-touch-icon background) |
| `#D96A00` | Wordmark gradient light end (3.5:1 on white, AA for large text) |

`#FC8019` never carries text. The wordmark gradient runs from `#B84E00` to
`#D96A00` so both ends stay at or above 3:1 on white (AA for large text).

## Files

- `logo-mark.svg`: the simplified lamp-with-sprout mark, 64x64 viewBox.
- `mascot-happy.svg`: default avatar and empty states.
- `mascot-thinking.svg`: while the agent is streaming.
- `mascot-apologetic.svg`: error states.
- `mascot-celebrating.svg`: order placed.

The mascot files share one body geometry; only the face and small extras
differ. Long path data is wrapped across lines (XML normalizes the breaks to
spaces).

## Usage rules

- Minimum size: the mark stays legible from 16px (favicon) up; below 24px the
  lid finial and handle thin out first, the body and sprout carry the read.
- Clear space: keep at least 1/8 of the mark height free on all sides.
- Do not recolor outside the palette, rotate, skew, or add gradients/shadows.
- The mascot is decorative by default; give it a `title` only when it carries
  meaning (for example an error state that words do not already cover).

## Components and favicons

- `src/components/brand/` holds the runtime components (`LogoMark`,
  `Wordmark`, `Mascot`) as inline JSX. The `.svg` files here mirror the same
  geometry for standalone use; `brand.test.tsx` pins that every component path
  appears in its asset file.
- `public/favicon.svg` is a byte-identical copy of `logo-mark.svg`.
- `public/favicon.ico` packs 16/32/48px PNG renders of the mark into a
  PNG-in-ICO container.
- `public/apple-touch-icon.png` is a 180x180 render of the mark at 80% scale
  on the `#FDF0E7` brand tint, so iOS corner masking never clips artwork.
- Rasterization tooling: PNGs were rendered with headless Chrome (HTML wrapper
  around the SVG, 960px master box-downsampled for small sizes); the `.ico`
  container was assembled by a small dependency-free Node script. Regenerate
  from `logo-mark.svg` if the mark ever changes.
