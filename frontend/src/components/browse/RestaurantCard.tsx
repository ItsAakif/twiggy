// Presentational restaurant card for the browse grid: a cuisine-tinted
// gradient tile with an illustration motif (no emoji), the name, rating, eta,
// distance, price band, open status, and the matched dish count. Every
// interaction flows up through onOpen.

import type { RestaurantHit } from '../../types';
import { formatEta } from '../../utils/format';
import { formatInr } from '../../utils/money';
import { Badge, Button, Card } from '../primitives';

const CUISINE_GRADIENTS: Record<string, string> = {
  Biryani: 'linear-gradient(135deg, #f6a26b 0%, #e2725b 100%)',
  Chinese: 'linear-gradient(135deg, #f08a8a 0%, #c94f4f 100%)',
  Desserts: 'linear-gradient(135deg, #f7b8d4 0%, #d97bb0 100%)',
  Healthy: 'linear-gradient(135deg, #a8d5a2 0%, #5fa855 100%)',
  'North Indian': 'linear-gradient(135deg, #f7c873 0%, #e09b3d 100%)',
  Seafood: 'linear-gradient(135deg, #9ec9e8 0%, #4f8fbf 100%)',
  'South Indian': 'linear-gradient(135deg, #f9e29c 0%, #e3b94f 100%)',
  'Street Food': 'linear-gradient(135deg, #c5b3e6 0%, #8f6fc4 100%)',
};

const FALLBACK_GRADIENT = 'linear-gradient(135deg, #fdb88a 0%, #e2725b 100%)';

// A steaming bowl motif drawn with strokes, so it inherits the tile contrast.
function TileMotif() {
  return (
    <svg
      viewBox="0 0 64 64"
      className="h-16 w-16 text-white"
      aria-hidden="true"
      fill="none"
      stroke="currentColor"
      strokeWidth={3}
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      <path
        d="M14 34 h36 c0 11 -8 18 -18 18 s-18 -7 -18 -18 z"
        fill="currentColor"
        stroke="none"
        opacity={0.85}
      />
      <path d="M24 26 c0 -4 4 -4 4 -8" />
      <path d="M34 26 c0 -4 4 -4 4 -8" />
      <path d="M20 58 h24" />
    </svg>
  );
}

function Rating({ value }: { value: number }) {
  return (
    <Badge tone="success" className="gap-1">
      <svg width="10" height="10" viewBox="0 0 10 10" aria-hidden="true">
        <path
          d="M5 0.8 L6.2 3.6 L9.2 3.9 L7 5.9 L7.7 8.9 L5 7.4 L2.3 8.9 L3 5.9 L0.8 3.9 L3.8 3.6 Z"
          fill="currentColor"
        />
      </svg>
      <span className="tabular-nums">{value.toFixed(1)}</span>
      <span className="sr-only">rated {value.toFixed(1)} out of 5</span>
    </Badge>
  );
}

export function RestaurantCard({
  hit,
  onOpen,
}: {
  hit: RestaurantHit;
  onOpen: (restaurantId: string) => void;
}) {
  const gradient = CUISINE_GRADIENTS[hit.cuisine] ?? FALLBACK_GRADIENT;
  return (
    <Card
      interactive
      data-testid="restaurant-card"
      className="flex flex-col overflow-hidden"
    >
      <button
        type="button"
        className={[
          'flex flex-col text-left',
          'focus-visible:outline-2 focus-visible:outline-[var(--brand-strong)]',
        ].join(' ')}
        aria-label={`Open menu of ${hit.name}`}
        onClick={() => onOpen(hit.restaurant_id)}
      >
        <span
          className="relative flex h-28 items-center justify-center"
          style={{ background: gradient }}
        >
          <TileMotif />
          <span className="absolute left-3 top-3">
            <Badge tone="info" className="bg-white/85">
              {hit.cuisine}
            </Badge>
          </span>
        </span>
        <span className="flex flex-col gap-2 p-4">
          <span className="flex items-start justify-between gap-2">
            <span className="text-lg font-semibold text-[var(--text)]">{hit.name}</span>
            <Rating value={hit.rating} />
          </span>
          <span className="text-sm text-[var(--text-muted)]">
            {hit.cuisine}, {hit.city}
          </span>
          <span className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
            <span className="font-medium tabular-nums text-[var(--text)]">
              {formatEta(hit.eta_minutes)}
            </span>
            <span className="tabular-nums text-[var(--text-muted)]">
              {hit.distance_km.toFixed(1)} km
            </span>
            {hit.min_price_inr !== null && hit.max_price_inr !== null ? (
              <span className="tabular-nums text-[var(--text)]">
                {formatInr(hit.min_price_inr)} to {formatInr(hit.max_price_inr)}
              </span>
            ) : null}
          </span>
          <span className="flex flex-wrap items-center gap-2">
            <Badge tone={hit.orderable ? 'success' : 'warn'}>
              {hit.orderable ? 'Open now' : 'Closed'}
            </Badge>
            <span className="text-xs text-[var(--text-muted)]">
              {hit.dishes_matched}{' '}
              {hit.dishes_matched === 1 ? 'dish matches' : 'dishes match'} these filters
            </span>
          </span>
        </span>
      </button>
      <div className="px-4 pb-4">
        <Button
          variant="secondary"
          size="sm"
          onClick={() => onOpen(hit.restaurant_id)}
        >
          View menu
        </Button>
      </div>
    </Card>
  );
}
