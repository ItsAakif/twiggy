// Logo mark: the Twiggy genie lamp with a leafy twig sprouting from its spout,
// inlined as JSX so size and className work naturally and no runtime file
// fetch is needed. Decorative by default (aria-hidden); a title prop exposes
// an accessible name through role="img" and aria-label. The geometry mirrors
// assets/brand/logo-mark.svg, which is the standalone asset and the favicon
// source. Palette: #FC8019 identity fill, #B84E00 depth, #3E7D1F leaf accent.

export interface LogoMarkProps {
  size?: number;
  className?: string;
  title?: string;
}

const HANDLE_D = 'M15 33 C 3 31 2 49 14 52';
const FOOT_D = 'M19 53 L39 53 L44 59 L14 59 Z';
const BODY_D =
  'M29 29 C 21 29 15 35 12 43 C 9 51 16 54 29 54 ' +
  'C 42 54 49 51 46 43 C 43 35 37 29 29 29 Z';
const LID_D = 'M22 30 C 22 24 36 24 36 30 Z';
const SPOUT_D =
  'M42 48 C 50 44 55 35 56 22 L 50 21 ' + 'C 49 32 45 39 38 42 Z';
const STEM_D = 'M53 22 C 53 17 52 13 50 9';
const LEAF_LEFT_D = 'M50 10 C 43 11 37 8 36 2 C 43 1 49 4 50 10 Z';
const LEAF_RIGHT_D = 'M51 11 C 55 5 62 4 63 8 C 61 14 55 15 51 11 Z';

export function LogoMark({ size = 32, className, title }: LogoMarkProps) {
  return (
    <svg
      viewBox="0 0 64 64"
      width={size}
      height={size}
      className={className}
      role={title ? 'img' : undefined}
      aria-label={title}
      aria-hidden={title ? undefined : true}
    >
      <g transform="translate(-1.2 1.7)">
        <path
          d={HANDLE_D}
          fill="none"
          stroke="#FC8019"
          strokeWidth="4"
          strokeLinecap="round"
        />
        <path d={FOOT_D} fill="#B84E00" />
        <path d={BODY_D} fill="#FC8019" />
        <path d={LID_D} fill="#B84E00" />
        <circle cx="29" cy="22.5" r="2" fill="#B84E00" />
        <path d={SPOUT_D} fill="#FC8019" />
        <path
          d={STEM_D}
          fill="none"
          stroke="#3E7D1F"
          strokeWidth="3"
          strokeLinecap="round"
        />
        <path d={LEAF_LEFT_D} fill="#3E7D1F" />
        <path d={LEAF_RIGHT_D} fill="#3E7D1F" />
      </g>
    </svg>
  );
}
