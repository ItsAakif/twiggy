// Restaurant browse with working filters (city, cuisine, diet, veg only, max
// price, min rating, ETA, text search, open only) and sorting. The server echoes
// applied_filters, and those render as removable chips with a live result count.

import { useCallback, useEffect, useState } from 'react';
import { catalogApi } from '../api/endpoints';
import { toApiError, type Query } from '../api/http';
import { OpenStatus, RatingBadge } from '../components/markers';
import { Button, Chip, ErrorText, SelectField, StateText, TextField } from '../components/ui';
import type {
  AppliedFilters,
  CityView,
  RestaurantHit,
  RestaurantSearchResponse,
  SortOrder,
} from '../types';
import { dietLabel, formatEta } from '../utils/format';
import { formatInr } from '../utils/money';

const PAGE_SIZE = 20;

// The eight dataset cuisines (verified in architecture-plan.md section 1). An
// unknown cuisine answers with an empty page by design, so the list can grow.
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
  q: string;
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
  q: '',
  openOnly: true,
  sort: 'relevance',
};

function buildQuery(filters: Filters, offset: number): Query {
  return {
    city: filters.city || undefined,
    cuisine: filters.cuisine || undefined,
    diet: filters.diet || undefined,
    veg: filters.vegOnly ? true : undefined,
    max_price: filters.maxPrice ? Number(filters.maxPrice) : undefined,
    min_rating: filters.minRating ? Number(filters.minRating) : undefined,
    eta_max: filters.etaMax ? Number(filters.etaMax) : undefined,
    q: filters.q || undefined,
    // The server defaults open_only to true and veg to false, so only send the
    // non-default value.
    open_only: filters.openOnly ? undefined : false,
    sort: filters.sort,
    limit: PAGE_SIZE,
    offset,
  };
}

interface AppliedChip {
  key: string;
  label: string;
  clear: () => void;
}

function appliedChips(
  applied: AppliedFilters,
  update: (patch: Partial<Filters>) => void,
): AppliedChip[] {
  const chips: AppliedChip[] = [];
  if (applied.city) {
    chips.push({
      key: 'city',
      label: `City: ${applied.city}`,
      clear: () => update({ city: '' }),
    });
  }
  if (applied.cuisine) {
    chips.push({
      key: 'cuisine',
      label: `Cuisine: ${applied.cuisine}`,
      clear: () => update({ cuisine: '' }),
    });
  }
  if (applied.diet) {
    chips.push({
      key: 'diet',
      label: `Diet: ${dietLabel(applied.diet)}`,
      clear: () => update({ diet: '' }),
    });
  }
  if (applied.veg) {
    chips.push({
      key: 'veg',
      label: 'Veg only',
      clear: () => update({ vegOnly: false }),
    });
  }
  if (applied.max_price_inr !== null) {
    chips.push({
      key: 'max_price',
      label: `Max price ${formatInr(applied.max_price_inr)}`,
      clear: () => update({ maxPrice: '' }),
    });
  }
  if (applied.min_rating !== null) {
    chips.push({
      key: 'min_rating',
      label: `Rating ${applied.min_rating} and up`,
      clear: () => update({ minRating: '' }),
    });
  }
  if (applied.eta_max_minutes !== null) {
    chips.push({
      key: 'eta_max',
      label: `ETA under ${applied.eta_max_minutes} min`,
      clear: () => update({ etaMax: '' }),
    });
  }
  if (applied.q) {
    chips.push({
      key: 'q',
      label: `Search: ${applied.q}`,
      clear: () => update({ q: '' }),
    });
  }
  if (!applied.open_only) {
    chips.push({
      key: 'open_only',
      label: 'Including closed',
      clear: () => update({ openOnly: true }),
    });
  }
  return chips;
}

export function BrowseView({ onOpenMenu }: { onOpenMenu: (restaurantId: string) => void }) {
  const [filters, setFilters] = useState<Filters>(EMPTY_FILTERS);
  const [cities, setCities] = useState<CityView[]>([]);
  const [items, setItems] = useState<RestaurantHit[]>([]);
  const [total, setTotal] = useState(0);
  const [applied, setApplied] = useState<AppliedFilters | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const update = useCallback((patch: Partial<Filters>) => {
    setFilters((current) => ({ ...current, ...patch }));
  }, []);

  const runSearch = useCallback(
    async (current: Filters, offset: number, append: boolean) => {
      setLoading(true);
      setError(null);
      try {
        const response: RestaurantSearchResponse = await catalogApi.restaurants(
          buildQuery(current, offset),
        );
        setItems((existing) => (append ? [...existing, ...response.restaurants] : response.restaurants));
        setTotal(response.total);
        setApplied(response.applied_filters);
      } catch (cause) {
        setError(toApiError(cause).message);
      } finally {
        setLoading(false);
      }
    },
    [],
  );

  useEffect(() => {
    catalogApi
      .cities()
      .then((response) => setCities(response.cities))
      .catch(() => setCities([]));
  }, []);

  useEffect(() => {
    void runSearch(filters, 0, false);
  }, [filters, runSearch]);

  const chips = applied ? appliedChips(applied, update) : [];

  return (
    <section aria-label="Browse restaurants">
      <h1 className="headline-md section-title">Browse restaurants</h1>

      <div className="card filters-card">
        <div className="filter-grid">
          <SelectField
            label="City"
            value={filters.city}
            onChange={(event) => update({ city: event.target.value })}
          >
            <option value="">Any city</option>
            {cities.map((item) => (
              <option key={item.name} value={item.name}>
                {item.name}
              </option>
            ))}
          </SelectField>

          <SelectField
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
          </SelectField>

          <SelectField
            label="Diet"
            value={filters.diet}
            onChange={(event) => update({ diet: event.target.value })}
          >
            <option value="">Any diet</option>
            <option value="veg">Veg</option>
            <option value="jain">Jain</option>
            <option value="eggetarian">Eggetarian</option>
            <option value="nonveg">Non-veg</option>
          </SelectField>

          <SelectField
            label="Sort by"
            value={filters.sort}
            onChange={(event) => update({ sort: event.target.value as SortOrder })}
          >
            <option value="relevance">Relevance</option>
            <option value="rating">Rating</option>
            <option value="eta">ETA</option>
            <option value="price">Price</option>
          </SelectField>

          <TextField
            label="Max price (INR)"
            type="number"
            min={1}
            inputMode="numeric"
            value={filters.maxPrice}
            onChange={(event) => update({ maxPrice: event.target.value })}
          />

          <TextField
            label="Min rating"
            type="number"
            min={0}
            max={5}
            step={0.1}
            inputMode="decimal"
            value={filters.minRating}
            onChange={(event) => update({ minRating: event.target.value })}
          />

          <TextField
            label="ETA under (min)"
            type="number"
            min={1}
            inputMode="numeric"
            value={filters.etaMax}
            onChange={(event) => update({ etaMax: event.target.value })}
          />

          <TextField
            label="Search dishes or restaurants"
            type="search"
            value={filters.q}
            onChange={(event) => update({ q: event.target.value })}
          />
        </div>

        <div className="row">
          <label className="checkbox">
            <input
              type="checkbox"
              checked={filters.vegOnly}
              onChange={(event) => update({ vegOnly: event.target.checked })}
            />
            <span>Veg only</span>
          </label>
          <label className="checkbox">
            <input
              type="checkbox"
              checked={filters.openOnly}
              onChange={(event) => update({ openOnly: event.target.checked })}
            />
            <span>Open now only</span>
          </label>
        </div>
      </div>

      <div className="results-meta">
        <p className="body-sm muted" aria-live="polite">
          {loading && items.length === 0
            ? 'Searching restaurants...'
            : `${total} ${total === 1 ? 'restaurant' : 'restaurants'} found`}
        </p>
        {chips.length > 0 ? (
          <Button variant="secondary" className="btn-small" onClick={() => setFilters(EMPTY_FILTERS)}>
            Clear all filters
          </Button>
        ) : null}
      </div>

      {chips.length > 0 ? (
        <div className="chip-row mb-base">
          {chips.map((chip) => (
            <Chip key={chip.key} selected onClick={chip.clear}>
              {chip.label}
            </Chip>
          ))}
        </div>
      ) : null}

      {error ? <ErrorText message={error} /> : null}

      {!loading && !error && items.length === 0 ? (
        <StateText>No restaurants match these filters. Clear a filter and retry.</StateText>
      ) : null}

      <div className="restaurant-list">
        {items.map((restaurant) => (
          <article
            key={restaurant.restaurant_id}
            className="card card-interactive restaurant-card"
            onClick={() => onOpenMenu(restaurant.restaurant_id)}
          >
            <div className="restaurant-card-top">
              <h2 className="title-md">{restaurant.name}</h2>
              <RatingBadge rating={restaurant.rating} />
            </div>
            <p className="body-sm muted">
              {restaurant.cuisine}, {restaurant.city}
            </p>
            <div className="restaurant-card-meta">
              <span className="eta tnum">{formatEta(restaurant.eta_minutes)}</span>
              <span className="body-sm muted tnum">{restaurant.distance_km.toFixed(1)} km</span>
              {restaurant.min_price_inr !== null && restaurant.max_price_inr !== null ? (
                <span className="price tnum">
                  {formatInr(restaurant.min_price_inr)} to {formatInr(restaurant.max_price_inr)}
                </span>
              ) : null}
              <OpenStatus orderable={restaurant.orderable} />
            </div>
            <p className="hint">
              {restaurant.dishes_matched}{' '}
              {restaurant.dishes_matched === 1 ? 'dish matches' : 'dishes match'} these filters
            </p>
            <div>
              <Button
                variant="secondary"
                className="btn-small"
                onClick={(event) => {
                  event.stopPropagation();
                  onOpenMenu(restaurant.restaurant_id);
                }}
              >
                View menu
              </Button>
            </div>
          </article>
        ))}
      </div>

      {items.length > 0 && items.length < total ? (
        <div className="row mt-base">
          <Button
            variant="secondary"
            disabled={loading}
            onClick={() => void runSearch(filters, items.length, true)}
          >
            {loading ? 'Loading...' : `Load more restaurants (${items.length} of ${total})`}
          </Button>
        </div>
      ) : null}
    </section>
  );
}
