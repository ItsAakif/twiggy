# Illustration assets

Local SVG scenes for the Twiggy redesign. No emoji and no remote image
requests: every scene ships in this folder and renders through the
`Illustration` component in `src/components/Illustration.tsx`.

## Source and license

All eight scenes come from unDraw (https://undraw.co), which offers its
illustrations under a free license for commercial and personal use with no
attribution required. The scenes were downloaded from the unDraw CDN and
recolored onto the brand family so the set carries one hue:

- The single accent `#6C63FF` became the brand primary `#FC8019`.
- Secondary accent hues were mapped to the nearest brand tints rather than
  matched exactly; the mid and pale tiers come out somewhat lighter (measured
  up to about 16 L*), so shapes keep their roles but the shading reads softer
  than the unDraw original:

| unDraw secondary | Became | Reason |
| --- | --- | --- |
| `#FF6584`, `#FF6884`, `#FF7F8E` | `#FC8019` | vivid pinks to brand primary |
| `#FFAB50`, `#94CC79`, `#ED9DA0` | `#FFD9B8` | mid tones to the light brand tint |
| `#FFD77C`, `#FFE09C`, `#FFB6B6`, `#E7C4C3` | `#FDF0E7` | pale tones to the palest brand tint |
| `#9F616A` | `#B84E00` | dark mauve to brand strong, keeps depth |

- unDraw neutral grays and darks (`#E6E6E6`, `#F2F2F2`, `#D6D6E3`, `#3F3D56`,
  `#2F2E41`, `#090814`, `#231F20`) are hue-less and were kept as downloaded.

`Illustration.test.tsx` scans every scene and fails if any secondary hue
outside the brand family survives.

| File | unDraw scene | Source slug |
| --- | --- | --- |
| auth-hero.svg | Order food | order-food_c92i |
| browsing.svg | Groceries | groceries_4via |
| empty-cart.svg | Nobody home | nobody-home_znfu |
| empty-orders.svg | Empty mailbox | empty-mailbox_ef0e |
| error.svg | Connection failed | connection-failed_obln |
| no-results.svg | File search | file-search_cbur |
| order-tracking.svg | Order status | order-status_swsl |
| success.svg | Order delivered | order-delivered_gy61 |

License note: unDraw illustrations are free to use in commercial and
non-commercial projects, and no attribution is required. See
https://undraw.co/license for the full license text.

## Original artwork

`plate.svg` is not from unDraw: it was drawn for this project on the same
brand palette (brand orange `#FC8019`, brand strong `#B84E00`, tints
`#FDF0E7`/`#FFD9B8`, leaf `#3E7D1F`, ink `#282C3F`) and is original artwork
of the Twiggy project, used on the landing page hero.
