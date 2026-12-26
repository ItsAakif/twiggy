// Results grid for browse: skeleton cards while the first page loads, then the
// restaurant cards. Presentational; interactions flow up through onOpen.

import type { RestaurantHit } from '../../types';
import { Skeleton } from '../primitives';
import { RestaurantCard } from './RestaurantCard';

const SKELETON_COUNT = 6;

export function RestaurantGrid({
  hits,
  loading = false,
  onOpen,
}: {
  hits: RestaurantHit[];
  loading?: boolean;
  onOpen: (restaurantId: string) => void;
}) {
  if (loading && hits.length === 0) {
    return (
      <div
        className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3"
        aria-label="Loading restaurants"
      >
        {Array.from({ length: SKELETON_COUNT }, (_, index) => (
          <div
            key={index}
            data-testid="restaurant-skeleton"
            className={[
              'flex flex-col gap-3 rounded-[var(--radius-card)]',
              'border border-[var(--color-border)] bg-[var(--surface)] p-4',
            ].join(' ')}
          >
            <Skeleton className="h-28 w-full" />
            <Skeleton className="h-5 w-2/3" />
            <Skeleton className="h-4 w-1/2" />
            <Skeleton className="h-4 w-1/3" />
          </div>
        ))}
      </div>
    );
  }
  return (
    <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3">
      {hits.map((hit) => (
        <RestaurantCard key={hit.restaurant_id} hit={hit} onOpen={onOpen} />
      ))}
    </div>
  );
}
