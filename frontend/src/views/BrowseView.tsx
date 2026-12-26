// Restaurant browse restyled on the redesign primitives. The city filter
// defaults to the profile city and is sent explicitly; the city chip renders
// only for an explicit user choice, never from the server echo alone. Chips
// derive from user-set filter state, not from the applied-filters echo. The
// search text is debounced with abort and latest-wins, so fast typing issues
// one request with the final query.

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { catalogApi } from '../api/endpoints';
import { toApiError, type Query } from '../api/http';
import { Illustration } from '../components/Illustration';
import { FilterSheet } from '../components/browse/FilterSheet';
import { RestaurantGrid } from '../components/browse/RestaurantGrid';
import { Button, Card, Chip, Input, Select } from '../components/primitives';
import { useAuth } from '../state/auth';
import type { CityView, RestaurantHit, SortOrder } from '../types';
import { dietLabel } from '../utils/format';
import { formatInr } from '../utils/money';
import { raceWithSignal, useDebouncedSearch } from '../utils/useDebouncedSearch';
import { useMediaQuery } from '../utils/useMediaQuery';

const PAGE_SIZE = 20;

// The eight dataset cuisines. An unknown cuisine answers with an empty page by
// design, so the list can grow.
const CUISINES = [
  'Biryani',
  'Chinese',
  'Desserts',
  'Healthy',
  'North Indian',
  'Seafood',
  'South Indian',
  'Street Food',
];

interface Filters {
  city: string;
  cuisine: string;
  diet: string;
  vegOnly: boolean;
  maxPrice: string;
  minRating: string;
  etaMax: string;
  openOnly: boolean;
  sort: SortOrder;
}

const EMPTY_FILTERS: Filters = {
  city: '',
  cuisine: '',
  diet: '',
  vegOnly: false,
  maxPrice: '',
  minRating: '',
  etaMax: '',
  openOnly: true,
  sort: 'relevance',
};

function buildQuery(filters: Filters, q: string, offset: number): Query {
  return {
    city: filters.city || undefined,
    cuisine: filters.cuisine || undefined,
    diet: filters.diet || undefined,
    veg: filters.vegOnly ? true : undefined,
    max_price: filters.maxPrice ? Number(filters.maxPrice) : undefined,
    min_rating: filters.minRating ? Number(filters.minRating) : undefined,
    eta_max: filters.etaMax ? Number(filters.etaMax) : undefined,
    q: q || undefined,
    // The server defaults open_only to true and veg to false, so only send the
    // non-default value.
    open_only: filters.openOnly ? undefined : false,
    sort: filters.sort,
    limit: PAGE_SIZE,
    offset,
  };
}

interface ChipSpec {
  key: string;
  label: string;
  clear: () => void;
}

export function BrowseView({
  onOpenMenu,
}: {
  onOpenMenu: (restaurantId: string) => void;
}) {
  const { profile } = useAuth();
  const profileCity = profile?.city ?? '';
  const [filters, setFilters] = useState<Filters>(() => ({
    ...EMPTY_FILTERS,
    city: profileCity,
  }));
  // The profile city is a default, not a choice: the chip appears only after
  // the user picks a city in the dropdown themselves.
  const [cityExplicit, setCityExplicit] = useState(false);
  const [query, setQuery] = useState('');
  const [cities, setCities] = useState<CityView[]>([]);
  const [items, setItems] = useState<RestaurantHit[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [nonce, setNonce] = useState(0);
  const [sheetOpen, setSheetOpen] = useState(false);
  // Raw pagination window: advanced by the fetched row count, not the deduped
  // list length, so an overlapping page cannot pull the next offset backwards.
  const offsetRef = useRef(0);
  // Below the md breakpoint the filter grid collapses into a sheet.
  const isMobile = useMediaQuery('(max-width: 767px)');

  const update = useCallback((patch: Partial<Filters>) => {
    setFilters((current) => ({ ...current, ...patch }));
  }, []);

  // Only the search text is debounced; every other filter change searches
  // immediately. Each request aborts the previous one, and only the latest
  // request may apply its response.
  const { debounced, beginRequest, isStale } = useDebouncedSearch(query, 300);

  const activeFilters = useMemo(
    () => ({ filters, q: debounced, nonce }),
    [filters, debounced, nonce],
  );

  useEffect(() => {
    catalogApi
      .cities()
      .then((response) => setCities(response.cities))
      .catch(() => setCities([]));
  }, []);

  useEffect(() => {
    const { requestId, signal } = beginRequest();
    // A new search restarts the raw pagination window.
    offsetRef.current = 0;
    setLoading(true);
    // A page one search replaces the list, so any in-flight append is dead.
    setLoadingMore(false);
    setError(null);
    raceWithSignal(
      catalogApi.restaurants(buildQuery(activeFilters.filters, activeFilters.q, 0)),
      signal,
    )
      .then((response) => {
        if (isStale(requestId)) {
          return;
        }
        offsetRef.current = response.restaurants.length;
        setItems(response.restaurants);
        setTotal(response.total);
      })
      .catch((cause: unknown) => {
        if (signal.aborted || isStale(requestId)) {
          return;
        }
        setError(toApiError(cause).message);
      })
      .finally(() => {
        if (!signal.aborted && !isStale(requestId)) {
          setLoading(false);
        }
      });
  }, [activeFilters, beginRequest, isStale]);

  const loadMore = useCallback(() => {
    const offset = offsetRef.current;
    if (loading || loadingMore || offset === 0 || offset >= total) {
      return;
    }
    const { requestId, signal } = beginRequest();
    setLoadingMore(true);
    setError(null);
    raceWithSignal(
      catalogApi.restaurants(
        buildQuery(activeFilters.filters, activeFilters.q, offset),
      ),
      signal,
    )
      .then((response) => {
        if (isStale(requestId)) {
          return;
        }
        // Advance by the raw fetched count even when dedup drops rows, so the
        // next request reads the next server window instead of repeating one.
        offsetRef.current = offset + response.restaurants.length;
        setItems((existing) => {
          // Pages can overlap when the data shifts between requests; never
          // render the same restaurant twice.
          const seen = new Set(existing.map((hit) => hit.restaurant_id));
          const fresh = response.restaurants.filter((hit) => !seen.has(hit.restaurant_id));
          return [...existing, ...fresh];
        });
        setTotal(response.total);
      })
      .catch((cause: unknown) => {
        if (signal.aborted || isStale(requestId)) {
          return;
        }
        setError(toApiError(cause).message);
      })
      .finally(() => {
        if (!signal.aborted && !isStale(requestId)) {
          setLoadingMore(false);
        }
      });
  }, [loading, loadingMore, total, activeFilters, beginRequest, isStale]);

  // Infinite scroll: the sentinel loads the next page when it enters the
  // viewport. The button below stays as the explicit fallback and the test
  // hook, and no observer exists in environments without IntersectionObserver.
  const sentinelRef = useRef<HTMLDivElement | null>(null);
  const hasMore = offsetRef.current > 0 && offsetRef.current < total;

  useEffect(() => {
    const node = sentinelRef.current;
    if (!node || !hasMore || loading || loadingMore) {
      return;
    }
    if (typeof IntersectionObserver === 'undefined') {
      return;
    }
    const observer = new IntersectionObserver((entries) => {
      if (entries.some((entry) => entry.isIntersecting)) {
        loadMore();
      }
    });
    observer.observe(node);
    return () => observer.disconnect();
  }, [hasMore, loading, loadingMore, loadMore]);

  // Chips derive from user-set state only. The server echo never produces a
  // chip, so the default centre cannot masquerade as a user choice.
  const chips = useMemo<ChipSpec[]>(() => {
    const list: ChipSpec[] = [];
    if (cityExplicit && filters.city) {
      list.push({
        key: 'city',
        label: `City: ${filters.city}`,
        clear: () => {
          update({ city: '' });
          setCityExplicit(false);
        },
      });
    }
    if (filters.cuisine) {
      list.push({
        key: 'cuisine',
        label: `Cuisine: ${filters.cuisine}`,
        clear: () => update({ cuisine: '' }),
      });
    }
    if (filters.diet) {
      list.push({
        key: 'diet',
        label: `Diet: ${dietLabel(filters.diet)}`,
        clear: () => update({ diet: '' }),
      });
    }
    if (filters.vegOnly) {
      list.push({
        key: 'veg',
        label: 'Veg only',
        clear: () => update({ vegOnly: false }),
      });
    }
    if (filters.maxPrice) {
      list.push({
        key: 'max_price',
        label: `Max price ${formatInr(Number(filters.maxPrice))}`,
        clear: () => update({ maxPrice: '' }),
      });
    }
    if (filters.minRating) {
      list.push({
        key: 'min_rating',
        label: `Rating ${filters.minRating} and up`,
        clear: () => update({ minRating: '' }),
      });
    }
    if (filters.etaMax) {
      list.push({
        key: 'eta_max',
        label: `ETA under ${filters.etaMax} min`,
        clear: () => update({ etaMax: '' }),
      });
    }
    if (query) {
      list.push({
        key: 'q',
        label: `Search: ${query}`,
        clear: () => setQuery(''),
      });
    }
    if (!filters.openOnly) {
      list.push({
        key: 'open_only',
        label: 'Including closed',
        clear: () => update({ openOnly: true }),
      });
    }
    return list;
  }, [filters, query, cityExplicit, update]);

  const clearAll = () => {
    setFilters(EMPTY_FILTERS);
    setCityExplicit(false);
    setQuery('');
  };

  const filterFields = (
    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
      <Select
        label="City"
        value={filters.city}
        onChange={(event) => {
          const next = event.target.value;
          update({ city: next });
          setCityExplicit(next !== '');
        }}
      >
        <option value="">Any city</option>
        {cities.map((item) => (
          <option key={item.name} value={item.name}>
            {item.name}
          </option>
        ))}
      </Select>

      <Select
        label="Cuisine"
        value={filters.cuisine}
        onChange={(event) => update({ cuisine: event.target.value })}
      >
        <option value="">Any cuisine</option>
        {CUISINES.map((value) => (
          <option key={value} value={value}>
            {value}
          </option>
        ))}
      </Select>

      <Select
        label="Diet"
        value={filters.diet}
        onChange={(event) => update({ diet: event.target.value })}
      >
        <option value="">Any diet</option>
        <option value="veg">Veg</option>
        <option value="jain">Jain</option>
        <option value="eggetarian">Eggetarian</option>
        <option value="nonveg">Non-veg</option>
      </Select>

      <Select
        label="Sort by"
        value={filters.sort}
        onChange={(event) => update({ sort: event.target.value as SortOrder })}
      >
        <option value="relevance">Relevance</option>
        <option value="rating">Rating</option>
        <option value="eta">ETA</option>
        <option value="price">Price</option>
      </Select>

      <Input
        label="Max price (INR)"
        type="number"
        min={1}
        inputMode="numeric"
        value={filters.maxPrice}
        onChange={(event) => update({ maxPrice: event.target.value })}
      />

      <Input
        label="Min rating"
        type="number"
        min={0}
        max={5}
        step={0.1}
        inputMode="decimal"
        value={filters.minRating}
        onChange={(event) => update({ minRating: event.target.value })}
      />

      <Input
        label="ETA under (min)"
        type="number"
        min={1}
        inputMode="numeric"
        value={filters.etaMax}
        onChange={(event) => update({ etaMax: event.target.value })}
      />

      <div className="flex flex-col justify-end gap-2">
        <label className="flex min-h-11 items-center gap-2 text-sm text-[var(--text)]">
          <input
            type="checkbox"
            className="h-5 w-5 accent-[var(--brand-strong)]"
            checked={filters.vegOnly}
            onChange={(event) => update({ vegOnly: event.target.checked })}
          />
          <span>Veg only</span>
        </label>
        <label className="flex min-h-11 items-center gap-2 text-sm text-[var(--text)]">
          <input
            type="checkbox"
            className="h-5 w-5 accent-[var(--brand-strong)]"
            checked={filters.openOnly}
            onChange={(event) => update({ openOnly: event.target.checked })}
          />
          <span>Open now only</span>
        </label>
      </div>
    </div>
  );

  return (
    <section aria-label="Browse restaurants" className="flex flex-col gap-4">
      <header className="flex flex-col gap-1">
        <h1 className="text-2xl font-bold text-[var(--text)]">Browse restaurants</h1>
        <p className="text-sm text-[var(--text-muted)]">
          {filters.city
            ? `Restaurants in ${filters.city}`
            : 'Restaurants across all cities'}
        </p>
      </header>

      <Input
        label="Search dishes or restaurants"
        type="search"
        value={query}
        placeholder="Try dosa, biryani, or a restaurant name"
        onChange={(event) => setQuery(event.target.value)}
      />

      {isMobile ? (
        <div className="flex items-center gap-2">
          <Button
            variant="secondary"
            aria-expanded={sheetOpen}
            onClick={() => setSheetOpen(true)}
          >
            Filters{chips.length > 0 ? ` (${chips.length})` : ''}
          </Button>
        </div>
      ) : (
        <Card className="p-4">{filterFields}</Card>
      )}
      <FilterSheet open={isMobile && sheetOpen} onClose={() => setSheetOpen(false)}>
        {filterFields}
      </FilterSheet>

      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-sm text-[var(--text-muted)]" aria-live="polite">
          {loading && items.length === 0
            ? 'Searching restaurants...'
            : filters.city
              ? `${total} ${total === 1 ? 'restaurant' : 'restaurants'} in ${filters.city} found`
              : `${total} ${total === 1 ? 'restaurant' : 'restaurants'} found`}
        </p>
        {chips.length > 0 ? (
          <Button variant="ghost" size="sm" onClick={clearAll}>
            Clear all filters
          </Button>
        ) : null}
      </div>

      {chips.length > 0 ? (
        <div className="flex flex-wrap gap-2">
          {chips.map((chip) => (
            <Chip
              key={chip.key}
              selected
              aria-label={`Remove filter ${chip.label}`}
              onClick={chip.clear}
            >
              {chip.label}
            </Chip>
          ))}
        </div>
      ) : null}

      {error ? (
        <div
          className={[
            'flex flex-col items-center gap-3 p-6 text-center',
            'rounded-[var(--radius-card)] border border-[var(--color-border)]',
            'bg-[var(--surface)]',
          ].join(' ')}
        >
          <Illustration
            name="error"
            className="h-32 w-auto"
            title="Something went wrong"
          />
          <p role="alert" className="text-sm text-[var(--color-nonveg)]">
            {error}
          </p>
          <Button
            variant="secondary"
            size="sm"
            onClick={() => setNonce((current) => current + 1)}
          >
            Retry
          </Button>
        </div>
      ) : null}

      {!loading && !error && items.length === 0 ? (
        <div className="flex flex-col items-center gap-3 py-6 text-center">
          <Illustration
            name="no-results"
            className="h-40 w-auto"
            title="No matching restaurants"
          />
          <p className="text-sm text-[var(--text-muted)]">
            No restaurants match these filters. Clear a filter and retry.
          </p>
        </div>
      ) : null}

      <RestaurantGrid hits={items} loading={loading} onOpen={onOpenMenu} />

      {hasMore ? (
        <div ref={sentinelRef} className="flex justify-center py-2">
          <Button variant="secondary" disabled={loadingMore} onClick={loadMore}>
            {loadingMore
              ? 'Loading more...'
              : `Load more restaurants (${items.length} of ${total})`}
          </Button>
        </div>
      ) : null}
    </section>
  );
}
