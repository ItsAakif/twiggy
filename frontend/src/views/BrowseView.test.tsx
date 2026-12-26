// @vitest-environment jsdom
/* BrowseView contract tests for slice B. The city filter defaults to the
   profile city and is sent explicitly, the city chip renders only for an
   explicit user choice (never from the server echo alone), the search text is
   debounced with abort and latest-wins, pagination resets on filter change and
   appends without duplicates, and the filters collapse into a sheet below the
   md breakpoint. The catalog mock echoes the server default centre (Bengaluru)
   whenever no city is requested, mirroring the real backend. */

import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type {
  AppliedFilters,
  CityView,
  RestaurantHit,
  RestaurantSearchResponse,
} from '../types';
import { BrowseView } from './BrowseView';

const mocks = vi.hoisted(() => ({
  profile: null as { city: string | null } | null,
  restaurants: vi.fn(),
  cities: vi.fn(),
}));

vi.mock('../api/endpoints', () => ({
  catalogApi: {
    restaurants: mocks.restaurants,
    cities: mocks.cities,
  },
}));

vi.mock('../state/auth', () => ({
  useAuth: () => ({ profile: mocks.profile }),
}));

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const CITIES: CityView[] = [
  { name: 'Pune', lat: 18.5, lng: 73.8, avg_speed_kmh: 20 },
  { name: 'Mumbai', lat: 19.1, lng: 72.9, avg_speed_kmh: 18 },
  { name: 'Bengaluru', lat: 12.9, lng: 77.6, avg_speed_kmh: 22 },
];

function makeHit(
  partial: Partial<RestaurantHit> & { restaurant_id: string },
): RestaurantHit {
  return {
    name: 'Test Restaurant',
    city: 'Pune',
    cuisine: 'South Indian',
    rating: 4.2,
    price_band: 2,
    is_open: true,
    orderable: true,
    open_hours: '9:00-23:00',
    description: '',
    description_is_untrusted: false,
    eta_minutes: 30,
    distance_km: 2.5,
    min_price_inr: 100,
    max_price_inr: 400,
    dishes_matched: 3,
    ...partial,
  };
}

function makeApplied(city: string): AppliedFilters {
  return {
    city,
    city_resolution: 'exact',
    cuisine: null,
    diet: null,
    veg: false,
    max_price_inr: null,
    min_rating: null,
    eta_max_minutes: null,
    q: null,
    restaurant_id: null,
    open_only: true,
    sort: 'relevance',
    limit: 20,
    offset: 0,
    user_lat: 0,
    user_lng: 0,
    avg_speed_kmh: 20,
    handling_buffer_minutes: 5,
    excluded_allergens: [],
    allowed_veg_types: ['veg', 'egg', 'nonveg'],
    require_jain_friendly: false,
    eta_rule: 'default',
  };
}

// The real backend resolves the default centre (Bengaluru) when no city is
// requested and echoes it back, which is what produced the misleading chip.
function makeResponse(
  query: Record<string, unknown>,
  hits: RestaurantHit[],
  total: number,
): RestaurantSearchResponse {
  const requested = typeof query.city === 'string' && query.city ? query.city : '';
  return {
    restaurants: hits,
    total,
    applied_filters: makeApplied(requested || 'Bengaluru'),
  };
}

function stubMatchMedia(options: { mobile?: boolean; reducedMotion?: boolean } = {}): void {
  const { mobile = false, reducedMotion = true } = options;
  window.matchMedia = vi.fn().mockImplementation((query: string) => {
    let matches = false;
    if (query.includes('prefers-reduced-motion')) {
      matches = reducedMotion;
    } else if (query.includes('767')) {
      matches = mobile;
    }
    return {
      matches,
      media: query,
      onchange: null,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      addListener: vi.fn(),
      removeListener: vi.fn(),
      dispatchEvent: vi.fn(),
    };
  }) as unknown as typeof window.matchMedia;
}

let container: HTMLDivElement;
let root: Root;

beforeEach(() => {
  stubMatchMedia({ mobile: false });
  mocks.profile = null;
  mocks.restaurants.mockReset();
  mocks.cities.mockReset();
  mocks.cities.mockResolvedValue({ cities: CITIES });
  mocks.restaurants.mockImplementation((query: Record<string, unknown>) =>
    Promise.resolve(makeResponse(query, [makeHit({ restaurant_id: 'R1' })], 1)),
  );
  container = document.createElement('div');
  document.body.appendChild(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
});

async function renderBrowse(onOpenMenu: (id: string) => void = () => {}): Promise<void> {
  await act(async () => {
    root.render(<BrowseView onOpenMenu={onOpenMenu} />);
  });
}

function fieldByLabel(label: string): HTMLElement {
  const control = findFieldByLabel(label);
  if (!control) {
    throw new Error(`No control found for label ${label}`);
  }
  return control;
}

function findFieldByLabel(label: string): HTMLElement | null {
  const found = Array.from(container.querySelectorAll('label')).find(
    (candidate) => candidate.textContent === label,
  );
  const id = found?.getAttribute('for');
  const control = id ? document.getElementById(id) : null;
  return control instanceof HTMLElement ? control : null;
}

function checkboxByLabel(text: string): HTMLInputElement {
  const found = Array.from(container.querySelectorAll('label')).find(
    (label) => (label.textContent ?? '').trim() === text,
  );
  const input = found?.querySelector('input[type="checkbox"]');
  if (!(input instanceof HTMLInputElement)) {
    throw new Error(`No checkbox found for label ${text}`);
  }
  return input;
}

function setSelectValue(select: HTMLElement, value: string): void {
  const setter = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value')?.set;
  setter?.call(select, value);
  select.dispatchEvent(new Event('change', { bubbles: true }));
}

function setInputValue(input: HTMLElement, value: string): void {
  const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')?.set;
  setter?.call(input, value);
  input.dispatchEvent(new Event('input', { bubbles: true }));
}

function click(element: HTMLElement): void {
  element.dispatchEvent(new MouseEvent('click', { bubbles: true }));
}

function buttonByText(text: string): HTMLButtonElement {
  const found = Array.from(container.querySelectorAll('button')).find((button) =>
    (button.textContent ?? '').includes(text),
  );
  if (!(found instanceof HTMLButtonElement)) {
    throw new Error(`No button found with text ${text}`);
  }
  return found;
}

function chipButtons(): HTMLButtonElement[] {
  return Array.from(container.querySelectorAll('button')).filter((button) =>
    (button.getAttribute('aria-label') ?? '').startsWith('Remove filter '),
  );
}

function cityChips(): HTMLButtonElement[] {
  return chipButtons().filter((chip) => (chip.textContent ?? '').includes('City:'));
}

function lastQuery(): Record<string, unknown> {
  const calls = mocks.restaurants.mock.calls;
  return calls[calls.length - 1][0] as Record<string, unknown>;
}

interface Deferred<T> {
  promise: Promise<T>;
  resolve: (value: T) => void;
}

function deferred<T>(): Deferred<T> {
  let resolve: (value: T) => void = () => {};
  const promise = new Promise<T>((res) => {
    resolve = res;
  });
  return { promise, resolve };
}

// Serves one response per call, in order, echoing the request city like the
// real backend does.
function mockPages(pages: { hits: RestaurantHit[]; total: number }[]): void {
  let index = 0;
  mocks.restaurants.mockImplementation((query: Record<string, unknown>) => {
    const page = pages[Math.min(index, pages.length - 1)];
    index += 1;
    return Promise.resolve(makeResponse(query, page.hits, page.total));
  });
}

describe('filter sheet and filter wiring', () => {
  it('collapses the filters into a sheet below the md breakpoint', async () => {
    stubMatchMedia({ mobile: true });
    mocks.profile = { city: 'Pune' };
    await renderBrowse();
    expect(findFieldByLabel('Cuisine')).toBeNull();
    expect(container.querySelector('[role="dialog"]')).toBeNull();
    await act(async () => {
      click(buttonByText('Filters'));
    });
    expect(container.querySelector('[role="dialog"]')).not.toBeNull();
    expect(findFieldByLabel('Cuisine')).not.toBeNull();
    await act(async () => {
      window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }));
    });
    expect(container.querySelector('[role="dialog"]')).toBeNull();
    expect(findFieldByLabel('Cuisine')).toBeNull();
  });

  it('renders the filters inline above the md breakpoint', async () => {
    stubMatchMedia({ mobile: false });
    mocks.profile = { city: 'Pune' };
    await renderBrowse();
    expect(findFieldByLabel('Cuisine')).not.toBeNull();
    expect(container.querySelector('[role="dialog"]')).toBeNull();
    const toggle = Array.from(container.querySelectorAll('button')).find(
      (button) => (button.textContent ?? '').trim() === 'Filters',
    );
    expect(toggle).toBeUndefined();
  });

  it('keeps every filter control wired to the request query', async () => {
    mocks.profile = { city: 'Pune' };
    await renderBrowse();
    await act(async () => {
      setSelectValue(fieldByLabel('Cuisine'), 'Biryani');
    });
    expect(lastQuery().cuisine).toBe('Biryani');
    await act(async () => {
      setSelectValue(fieldByLabel('Diet'), 'veg');
    });
    expect(lastQuery().diet).toBe('veg');
    await act(async () => {
      setSelectValue(fieldByLabel('Sort by'), 'rating');
    });
    expect(lastQuery().sort).toBe('rating');
    await act(async () => {
      setInputValue(fieldByLabel('Max price (INR)'), '500');
    });
    expect(lastQuery().max_price).toBe(500);
    await act(async () => {
      setInputValue(fieldByLabel('Min rating'), '4');
    });
    expect(lastQuery().min_rating).toBe(4);
    await act(async () => {
      setInputValue(fieldByLabel('ETA under (min)'), '30');
    });
    expect(lastQuery().eta_max).toBe(30);
    await act(async () => {
      click(checkboxByLabel('Veg only'));
    });
    expect(lastQuery().veg).toBe(true);
    await act(async () => {
      click(checkboxByLabel('Open now only'));
    });
    expect(lastQuery().open_only).toBe(false);
  });

  it('applies filters chosen inside the mobile sheet', async () => {
    stubMatchMedia({ mobile: true });
    mocks.profile = { city: 'Pune' };
    await renderBrowse();
    await act(async () => {
      click(buttonByText('Filters'));
    });
    await act(async () => {
      setSelectValue(fieldByLabel('Cuisine'), 'Desserts');
    });
    expect(lastQuery().cuisine).toBe('Desserts');
  });

  it('returns focus to the Filters trigger when the sheet closes', async () => {
    stubMatchMedia({ mobile: true });
    mocks.profile = { city: 'Pune' };
    await renderBrowse();
    const trigger = buttonByText('Filters');
    // A real click focuses the trigger first; jsdom does not, so focus it by
    // hand to model the browser before opening the sheet.
    trigger.focus();
    await act(async () => {
      click(trigger);
    });
    const dialog = container.querySelector('[role="dialog"]');
    expect(dialog).not.toBeNull();
    // Focus must move into the dialog first, otherwise the restore assertion
    // below would pass vacuously.
    expect(document.activeElement).toBe(dialog);
    await act(async () => {
      window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }));
    });
    expect(container.querySelector('[role="dialog"]')).toBeNull();
    expect(document.activeElement).toBe(trigger);
  });
});

describe('pagination and loading', () => {
  it('shows skeleton cards while the first page loads', async () => {
    const pending = deferred<RestaurantSearchResponse>();
    mocks.restaurants.mockImplementation(() => pending.promise);
    await renderBrowse();
    const skeletons = container.querySelectorAll('[data-testid="restaurant-skeleton"]');
    expect(skeletons.length).toBeGreaterThan(0);
    await act(async () => {
      pending.resolve(
        makeResponse({}, [makeHit({ restaurant_id: 'R1', name: 'Alpha' })], 1),
      );
      await Promise.resolve();
    });
    expect(container.querySelectorAll('[data-testid="restaurant-skeleton"]')).toHaveLength(0);
    expect(container.textContent).toContain('Alpha');
  });

  it('resets the list to page one when a filter changes', async () => {
    mocks.profile = { city: 'Pune' };
    mockPages([
      {
        hits: [
          makeHit({ restaurant_id: 'R1', name: 'Alpha' }),
          makeHit({ restaurant_id: 'R2', name: 'Beta' }),
        ],
        total: 4,
      },
      {
        hits: [
          makeHit({ restaurant_id: 'R3', name: 'Gamma' }),
          makeHit({ restaurant_id: 'R4', name: 'Delta' }),
        ],
        total: 4,
      },
      { hits: [makeHit({ restaurant_id: 'R5', name: 'Epsilon' })], total: 1 },
    ]);
    await renderBrowse();
    expect(container.textContent).toContain('Alpha');
    await act(async () => {
      click(buttonByText('Load more'));
    });
    expect(container.textContent).toContain('Gamma');
    await act(async () => {
      setSelectValue(fieldByLabel('Cuisine'), 'Biryani');
    });
    expect(container.textContent).toContain('Epsilon');
    expect(container.textContent).not.toContain('Alpha');
    expect(container.textContent).not.toContain('Gamma');
    expect(lastQuery().cuisine).toBe('Biryani');
    expect(lastQuery().offset).toBe(0);
  });

  it('appends the next page without duplicating overlapping rows', async () => {
    mocks.profile = { city: 'Pune' };
    mockPages([
      {
        hits: [
          makeHit({ restaurant_id: 'R1', name: 'Alpha' }),
          makeHit({ restaurant_id: 'R2', name: 'Beta' }),
        ],
        total: 3,
      },
      {
        hits: [
          makeHit({ restaurant_id: 'R2', name: 'Beta' }),
          makeHit({ restaurant_id: 'R3', name: 'Gamma' }),
        ],
        total: 3,
      },
    ]);
    await renderBrowse();
    await act(async () => {
      click(buttonByText('Load more'));
    });
    expect(container.textContent).toContain('Gamma');
    const cards = Array.from(
      container.querySelectorAll('[data-testid="restaurant-card"]'),
    );
    const names = cards.map((card) => card.textContent ?? '');
    expect(names.filter((text) => text.includes('Beta'))).toHaveLength(1);
    expect(cards).toHaveLength(3);
  });

  it('discards an in-flight page append when a filter changes mid-scroll', async () => {
    const append = deferred<RestaurantSearchResponse>();
    mocks.profile = { city: 'Pune' };
    let call = 0;
    mocks.restaurants.mockImplementation((query: Record<string, unknown>) => {
      call += 1;
      if (call === 1) {
        return Promise.resolve(
          makeResponse(query, [makeHit({ restaurant_id: 'R1', name: 'Alpha' })], 3),
        );
      }
      if (call === 2) {
        return append.promise;
      }
      return Promise.resolve(
        makeResponse(query, [makeHit({ restaurant_id: 'R9', name: 'Fresh' })], 1),
      );
    });
    await renderBrowse();
    await act(async () => {
      click(buttonByText('Load more'));
    });
    await act(async () => {
      setSelectValue(fieldByLabel('Cuisine'), 'Biryani');
    });
    await act(async () => {
      append.resolve(
        makeResponse({}, [makeHit({ restaurant_id: 'R2', name: 'Stale' })], 3),
      );
      await Promise.resolve();
    });
    expect(container.textContent).toContain('Fresh');
    expect(container.textContent).not.toContain('Stale');
  });

  it('loads the next page when the scroll sentinel intersects', async () => {
    const callbacks: IntersectionObserverCallback[] = [];
    class MockIntersectionObserver {
      constructor(callback: IntersectionObserverCallback) {
        callbacks.push(callback);
      }
      observe(): void {}
      unobserve(): void {}
      disconnect(): void {}
    }
    vi.stubGlobal('IntersectionObserver', MockIntersectionObserver);
    try {
      mocks.profile = { city: 'Pune' };
      mockPages([
        { hits: [makeHit({ restaurant_id: 'R1', name: 'Alpha' })], total: 2 },
        { hits: [makeHit({ restaurant_id: 'R2', name: 'Beta' })], total: 2 },
      ]);
      await renderBrowse();
      expect(callbacks.length).toBeGreaterThan(0);
      const callback = callbacks[callbacks.length - 1];
      await act(async () => {
        callback(
          [{ isIntersecting: true } as IntersectionObserverEntry],
          {} as IntersectionObserver,
        );
      });
      expect(mocks.restaurants).toHaveBeenCalledTimes(2);
      expect(lastQuery().offset).toBe(1);
      expect(container.textContent).toContain('Beta');
    } finally {
      vi.unstubAllGlobals();
    }
  });

  it('advances the request offset by the raw fetched count after an overlap', async () => {
    // Pages are keyed by the requested offset, like the real server window.
    // Page 2 overlaps page 1 by one row, so the deduped list grows by one
    // while the raw window advances by two.
    const pages: Record<number, { hits: RestaurantHit[]; total: number }> = {
      0: {
        hits: [
          makeHit({ restaurant_id: 'R1', name: 'Alpha' }),
          makeHit({ restaurant_id: 'R2', name: 'Beta' }),
        ],
        total: 5,
      },
      2: {
        hits: [
          makeHit({ restaurant_id: 'R2', name: 'Beta' }),
          makeHit({ restaurant_id: 'R3', name: 'Gamma' }),
        ],
        total: 5,
      },
      4: {
        hits: [
          makeHit({ restaurant_id: 'R4', name: 'Delta' }),
          makeHit({ restaurant_id: 'R5', name: 'Epsilon' }),
        ],
        total: 5,
      },
    };
    mocks.profile = { city: 'Pune' };
    mocks.restaurants.mockImplementation((query: Record<string, unknown>) => {
      const offset = Number(query.offset ?? 0);
      const page = pages[offset] ?? { hits: [], total: 5 };
      return Promise.resolve(makeResponse(query, page.hits, page.total));
    });
    await renderBrowse();
    await act(async () => {
      click(buttonByText('Load more'));
    });
    expect(lastQuery().offset).toBe(2);
    expect(container.textContent).toContain('Gamma');
    // The deduped list holds 3 rows, but the next request must read the raw
    // window at offset 4, not repeat offset 3.
    await act(async () => {
      click(buttonByText('Load more'));
    });
    expect(lastQuery().offset).toBe(4);
    expect(container.textContent).toContain('Delta');
    expect(container.textContent).toContain('Epsilon');
    const loadMoreVisible = Array.from(container.querySelectorAll('button')).some(
      (button) => (button.textContent ?? '').includes('Load more'),
    );
    expect(loadMoreVisible).toBe(false);
  });

  it('cannot wedge re-fetching one page when a page returns only duplicates', async () => {
    // Page at offset 1 returns only a row the list already holds. The raw
    // window must still advance, or every later click re-reads offset 1.
    const pages: Record<number, { hits: RestaurantHit[]; total: number }> = {
      0: { hits: [makeHit({ restaurant_id: 'R1', name: 'Alpha' })], total: 3 },
      1: { hits: [makeHit({ restaurant_id: 'R1', name: 'Alpha' })], total: 3 },
      2: { hits: [makeHit({ restaurant_id: 'R2', name: 'Beta' })], total: 3 },
    };
    mocks.profile = { city: 'Pune' };
    mocks.restaurants.mockImplementation((query: Record<string, unknown>) => {
      const offset = Number(query.offset ?? 0);
      const page = pages[offset] ?? { hits: [], total: 3 };
      return Promise.resolve(makeResponse(query, page.hits, page.total));
    });
    await renderBrowse();
    await act(async () => {
      click(buttonByText('Load more'));
    });
    // The duplicate added no row, but the raw window moved to offset 2.
    expect(container.textContent).not.toContain('Beta');
    await act(async () => {
      click(buttonByText('Load more'));
    });
    const offsets = mocks.restaurants.mock.calls.map(
      (call) => (call[0] as Record<string, unknown>).offset,
    );
    expect(offsets).toEqual([0, 1, 2]);
    expect(container.textContent).toContain('Beta');
    const loadMoreVisible = Array.from(container.querySelectorAll('button')).some(
      (button) => (button.textContent ?? '').includes('Load more'),
    );
    expect(loadMoreVisible).toBe(false);
  });
});

describe('debounced search', () => {
  it('issues exactly one request with the final query after typing quickly', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
    try {
      mocks.profile = { city: 'Pune' };
      await renderBrowse();
      expect(mocks.restaurants).toHaveBeenCalledTimes(1);
      const input = fieldByLabel('Search dishes or restaurants');
      for (const typed of ['d', 'do', 'dos', 'dosa']) {
        await act(async () => {
          setInputValue(input, typed);
        });
        act(() => {
          vi.advanceTimersByTime(50);
        });
      }
      // No request fired for the intermediate keystrokes.
      expect(mocks.restaurants).toHaveBeenCalledTimes(1);
      await act(async () => {
        vi.advanceTimersByTime(300);
      });
      expect(mocks.restaurants).toHaveBeenCalledTimes(2);
      expect(lastQuery().q).toBe('dosa');
    } finally {
      vi.useRealTimers();
    }
  });

  it('discards a stale response that arrives after a newer one', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
    try {
      const first = deferred<RestaurantSearchResponse>();
      const second = deferred<RestaurantSearchResponse>();
      mocks.profile = { city: 'Pune' };
      mocks.restaurants
        .mockImplementationOnce(() => first.promise)
        .mockImplementationOnce(() => second.promise);
      await renderBrowse();
      const input = fieldByLabel('Search dishes or restaurants');
      await act(async () => {
        setInputValue(input, 'dosa');
      });
      await act(async () => {
        vi.advanceTimersByTime(300);
      });
      expect(mocks.restaurants).toHaveBeenCalledTimes(2);
      await act(async () => {
        second.resolve(
          makeResponse({}, [makeHit({ restaurant_id: 'R2', name: 'New Place' })], 1),
        );
        await Promise.resolve();
      });
      expect(container.textContent).toContain('New Place');
      await act(async () => {
        first.resolve(
          makeResponse({}, [makeHit({ restaurant_id: 'R1', name: 'Old Place' })], 1),
        );
        await Promise.resolve();
      });
      expect(container.textContent).toContain('New Place');
      expect(container.textContent).not.toContain('Old Place');
    } finally {
      vi.useRealTimers();
    }
  });
});

describe('city default and chip rule', () => {
  it('sends the profile city on the first request', async () => {
    mocks.profile = { city: 'Pune' };
    await renderBrowse();
    expect(mocks.restaurants).toHaveBeenCalledTimes(1);
    const query = mocks.restaurants.mock.calls[0][0] as Record<string, unknown>;
    expect(query.city).toBe('Pune');
  });

  it('sends no city value when the profile city is null', async () => {
    mocks.profile = { city: null };
    await renderBrowse();
    const query = mocks.restaurants.mock.calls[0][0] as Record<string, unknown>;
    expect(query.city).toBeUndefined();
  });

  it('sends no city value when there is no profile', async () => {
    mocks.profile = null;
    await renderBrowse();
    const query = mocks.restaurants.mock.calls[0][0] as Record<string, unknown>;
    expect(query.city).toBeUndefined();
  });

  it('renders no city chip from the server echo alone', async () => {
    mocks.profile = { city: null };
    await renderBrowse();
    expect(lastQuery().city).toBeUndefined();
    expect(container.textContent).not.toContain('City: Bengaluru');
    expect(cityChips()).toHaveLength(0);
  });

  it('renders no city chip for the profile default either', async () => {
    mocks.profile = { city: 'Pune' };
    await renderBrowse();
    expect(container.textContent).not.toContain('City: Pune');
    expect(cityChips()).toHaveLength(0);
  });

  it('renders one city chip after an explicit pick and clears chip and param', async () => {
    mocks.profile = { city: 'Pune' };
    await renderBrowse();
    await act(async () => {
      setSelectValue(fieldByLabel('City'), 'Mumbai');
    });
    expect(cityChips()).toHaveLength(1);
    expect(cityChips()[0].textContent).toContain('Mumbai');
    expect(lastQuery().city).toBe('Mumbai');
    await act(async () => {
      click(cityChips()[0]);
    });
    expect(cityChips()).toHaveLength(0);
    expect(lastQuery().city).toBeUndefined();
  });

  it('names the applied city in the results summary as plain text', async () => {
    mocks.profile = { city: 'Pune' };
    mocks.restaurants.mockImplementation((query: Record<string, unknown>) =>
      Promise.resolve(
        makeResponse(query, [makeHit({ restaurant_id: 'R1' })], 12),
      ),
    );
    await renderBrowse();
    expect(container.textContent).toContain('12 restaurants in Pune found');
    // The owner directive: the summary names the default city as plain text,
    // and the removable chip still appears only on an explicit user choice.
    expect(cityChips()).toHaveLength(0);
  });

  it('omits the city from the results summary when no city filter is active', async () => {
    mocks.profile = null;
    await renderBrowse();
    expect(container.textContent).toContain('1 restaurant found');
    expect(container.textContent).not.toContain('restaurant in');
  });
});
