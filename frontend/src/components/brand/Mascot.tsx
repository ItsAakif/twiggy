// Mascot: the Twiggy genie character, a lamp body with a simple face and a
// leafy twig sprout from the spout. Four expressions change the face (and
// small extras) over one shared body, so the character reads as one character.
// Decorative by default (aria-hidden); a title prop exposes an accessible name
// through role="img" and aria-label. Geometry mirrors the
// assets/brand/mascot-*.svg files. Palette: #FC8019 body, #B84E00 depth,
// #3E7D1F leaves, #282C3F ink face, #FDF0E7 bandage.

export type MascotExpression = 'happy' | 'thinking' | 'apologetic' | 'celebrating';

export interface MascotProps {
  expression?: MascotExpression;
  size?: number;
  className?: string;
  title?: string;
}

const INK = '#282C3F';
const ORANGE = '#FC8019';
const DEEP = '#B84E00';
const LEAF = '#3E7D1F';
const TINT = '#FDF0E7';

const HANDLE_D = 'M26 48 C 10 45 8 70 24 74';
const FOOT_D = 'M30 78 L62 78 L70 86 L22 86 Z';
const BODY_D =
  'M46 36 C 34 36 25 44 21 56 C 17 68 26 78 46 78 ' +
  'C 66 78 75 68 71 56 C 67 44 58 36 46 36 Z';
const LID_D = 'M34 37 C 34 29 58 29 58 37 Z';
const SPOUT_D = 'M61 73 C 73 67 81 52 84 30 L 75 29 ' + 'C 73 47 67 58 56 62 Z';
const STEM_D = 'M79 30 C 79 23 77 17 75 13';
const LEAF_LEFT_D = 'M75 14 C 65 16 56 12 54 4 C 64 2 73 6 75 14 Z';
const LEAF_RIGHT_D = 'M76 15 C 82 7 91 6 94 11 C 91 19 82 20 76 15 Z';
const SMILE_D = 'M38 66 Q 46 74 54 66';
const BROW_D = 'M50 47 Q 54 43 58 46';
const FROWN_D = 'M38 70 Q 46 62 54 70';
const BROW_LEFT_D = 'M32 50 Q 36 46 41 47';
const BROW_RIGHT_D = 'M51 47 Q 56 46 60 50';
const EYE_ARC_LEFT_D = 'M34 56 Q 38 50 42 56';
const EYE_ARC_RIGHT_D = 'M50 56 Q 54 50 58 56';
const LAUGH_D = 'M36 64 Q 46 80 56 64 Z';
const SPARK_BIG_D =
  'M20 9 L 21.25 12.75 L 25 14 L 21.25 15.25 L 20 19 ' +
  'L 18.75 15.25 L 15 14 L 18.75 12.75 Z';
const SPARK_SMALL_D =
  'M34 3 L 34.75 5.25 L 37 6 L 34.75 6.75 L 34 9 ' +
  'L 33.25 6.75 L 31 6 L 33.25 5.25 Z';

function Eyes() {
  return (
    <>
      <circle cx="38" cy="56" r="3.5" fill={INK} />
      <circle cx="54" cy="56" r="3.5" fill={INK} />
      <circle cx="37" cy="54.8" r="1.2" fill="#FFFFFF" />
      <circle cx="53" cy="54.8" r="1.2" fill="#FFFFFF" />
    </>
  );
}

function Face({ expression }: { expression: MascotExpression }) {
  if (expression === 'thinking') {
    return (
      <>
        <Eyes />
        <path
          d={BROW_D}
          fill="none"
          stroke={INK}
          strokeWidth="2.5"
          strokeLinecap="round"
        />
        <circle cx="46" cy="68" r="2.5" fill="none" stroke={INK} strokeWidth="2.5" />
      </>
    );
  }
  if (expression === 'apologetic') {
    return (
      <>
        <Eyes />
        <path
          d={BROW_LEFT_D}
          fill="none"
          stroke={INK}
          strokeWidth="2.5"
          strokeLinecap="round"
        />
        <path
          d={BROW_RIGHT_D}
          fill="none"
          stroke={INK}
          strokeWidth="2.5"
          strokeLinecap="round"
        />
        <path
          d={FROWN_D}
          fill="none"
          stroke={INK}
          strokeWidth="3"
          strokeLinecap="round"
        />
        <g transform="rotate(-25 32 70)">
          <rect
            x="24"
            y="66"
            width="16"
            height="7"
            rx="3.5"
            fill={TINT}
            stroke={DEEP}
            strokeWidth="1.5"
          />
          <circle cx="29" cy="69.5" r="0.9" fill={DEEP} />
          <circle cx="35" cy="69.5" r="0.9" fill={DEEP} />
        </g>
      </>
    );
  }
  if (expression === 'celebrating') {
    return (
      <>
        <path
          d={EYE_ARC_LEFT_D}
          fill="none"
          stroke={INK}
          strokeWidth="3"
          strokeLinecap="round"
        />
        <path
          d={EYE_ARC_RIGHT_D}
          fill="none"
          stroke={INK}
          strokeWidth="3"
          strokeLinecap="round"
        />
        <path d={LAUGH_D} fill={INK} />
        <path d={SPARK_BIG_D} fill={ORANGE} />
        <path d={SPARK_SMALL_D} fill={DEEP} />
      </>
    );
  }
  return (
    <>
      <Eyes />
      <path
        d={SMILE_D}
        fill="none"
        stroke={INK}
        strokeWidth="3"
        strokeLinecap="round"
      />
    </>
  );
}

export function Mascot({
  expression = 'happy',
  size = 96,
  className,
  title,
}: MascotProps) {
  return (
    <svg
      viewBox="0 0 96 96"
      width={size}
      height={size}
      className={className}
      role={title ? 'img' : undefined}
      aria-label={title}
      aria-hidden={title ? undefined : true}
    >
      <g transform="translate(-4 3.5)">
        <path
          d={HANDLE_D}
          fill="none"
          stroke={ORANGE}
          strokeWidth="5"
          strokeLinecap="round"
        />
        <path d={FOOT_D} fill={DEEP} />
        <path d={BODY_D} fill={ORANGE} />
        <path d={LID_D} fill={DEEP} />
        <circle cx="46" cy="28.5" r="3" fill={DEEP} />
        <path d={SPOUT_D} fill={ORANGE} />
        <path
          d={STEM_D}
          fill="none"
          stroke={LEAF}
          strokeWidth="4"
          strokeLinecap="round"
        />
        <path d={LEAF_LEFT_D} fill={LEAF} />
        <path d={LEAF_RIGHT_D} fill={LEAF} />
        <Face expression={expression} />
      </g>
    </svg>
  );
}
