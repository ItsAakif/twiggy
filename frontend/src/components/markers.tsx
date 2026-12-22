// Food data markers. Every color-coded meaning pairs color with shape and text,
// per WCAG 1.4.1 and DESIGN.md: veg and non-veg follow the FSSAI square convention,
// allergens carry a warning triangle plus the word "Contains", spice carries a
// flame icon plus a text level, and ratings pair a star with the number.

import type { VegType } from '../types';
import { spiceLabel, vegTypeLabel } from '../utils/format';

export function RatingBadge({ rating }: { rating: number }) {
  return (
    <span className="rating-badge">
      <svg width="10" height="10" viewBox="0 0 10 10" aria-hidden="true">
        <path
          d="M5 0.8 L6.2 3.6 L9.2 3.9 L7 5.9 L7.7 8.9 L5 7.4 L2.3 8.9 L3 5.9 L0.8 3.9 L3.8 3.6 Z"
          fill="currentColor"
        />
      </svg>
      <span className="tnum">{rating.toFixed(1)}</span>
      <span className="visually-hidden">rated {rating.toFixed(1)} out of 5</span>
    </span>
  );
}

export function DietMarker({ vegType }: { vegType: VegType }) {
  return (
    <span className={`diet-marker diet-${vegType}`}>
      <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true">
        <rect
          x="1"
          y="1"
          width="14"
          height="14"
          rx="2"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.5"
        />
        {vegType === 'nonveg' ? (
          <path d="M8 4 L12 11 L4 11 Z" fill="currentColor" />
        ) : vegType === 'veg' ? (
          <circle cx="8" cy="8" r="3.5" fill="currentColor" />
        ) : (
          <circle cx="8" cy="8" r="3.5" fill="none" stroke="currentColor" strokeWidth="1.5" />
        )}
      </svg>
      <span className="label-sm">{vegTypeLabel(vegType)}</span>
    </span>
  );
}

export function AllergenChip({
  allergen,
  onYourList = false,
}: {
  allergen: string;
  onYourList?: boolean;
}) {
  const name = allergen.replace(/_/g, ' ');
  return (
    <span className={`allergen-chip ${onYourList ? 'allergen-chip-highlight' : ''}`.trim()}>
      <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true">
        <path
          d="M6 1 L11 10.5 L1 10.5 Z"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.4"
          strokeLinejoin="round"
        />
        <path d="M6 4.6 L6 7.4" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" />
        <circle cx="6" cy="9" r="0.8" fill="currentColor" />
      </svg>
      <span>{onYourList ? `Contains ${name}, on your allergen list` : `Contains ${name}`}</span>
    </span>
  );
}

export function SpiceLabel({ level }: { level: number }) {
  return (
    <span className="spice-label">
      <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true">
        <path
          d="M6 1 C6 1 2.5 4 2.5 7 A3.5 3.5 0 0 0 9.5 7 C9.5 4 6 1 6 1 Z"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.3"
          strokeLinejoin="round"
        />
      </svg>
      <span>
        {spiceLabel(level)} ({level}/5)
      </span>
    </span>
  );
}

export function OpenStatus({ orderable }: { orderable: boolean }) {
  return (
    <span className={`open-status ${orderable ? 'is-open' : 'is-closed'}`}>
      <span className="dot" aria-hidden="true" />
      <span>{orderable ? 'Open now' : 'Closed, cannot take orders'}</span>
    </span>
  );
}

export function JainLabel() {
  return <span className="label-sm is-open">Jain friendly</span>;
}
