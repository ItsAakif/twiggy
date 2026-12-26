// @vitest-environment jsdom
/* ProfileView tests for the redesign slice. The editor renders the diet and
   allergen fields as chip groups with the saved values selected, the city
   select lists the six catalogue cities with the saved city preserved, and
   the budget input stays numeric. The save test pins the PATCH payload to the
   byte-identical pre-redesign shape after editing the form. Auth state and
   the cities endpoint are mocked; the fixture is a saved Pune profile. */

import { act, type ReactNode } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const saveProfile = vi.hoisted(() => vi.fn());

const PROFILE = vi.hoisted(() => ({
  email: 'asha@example.com',
  source: 'password',
  display_name: 'Asha',
  phone: null,
  diet: 'eggetarian',
  allergens: ['soy', 'shellfish'],
  default_budget_inr: 500,
  address_line: '12 MG Road',
  city: 'Pune',
  lat: 18.52,
  lng: 73.86,
  city_resolution: 'exact',
}));

vi.mock('../state/auth', () => ({
  useAuth: () => ({
    status: 'authenticated',
    // The same object reference every call: ProfileView's load effect keys on
    // profile identity, so a fresh object per render would wipe form edits.
    profile: PROFILE,
    login: vi.fn(),
    signup: vi.fn(),
    logout: vi.fn(),
    saveProfile,
  }),
}));

vi.mock('../api/endpoints', () => ({
  catalogApi: {
    cities: () =>
      Promise.resolve({
        cities: [
          { name: 'Bengaluru', lat: 12.97, lng: 77.59, avg_speed_kmh: 20 },
          { name: 'Chennai', lat: 13.08, lng: 80.27, avg_speed_kmh: 20 },
          { name: 'Delhi', lat: 28.61, lng: 77.21, avg_speed_kmh: 20 },
          { name: 'Hyderabad', lat: 17.38, lng: 78.49, avg_speed_kmh: 20 },
          { name: 'Mumbai', lat: 19.08, lng: 72.88, avg_speed_kmh: 20 },
          { name: 'Pune', lat: 18.52, lng: 73.86, avg_speed_kmh: 20 },
        ],
      }),
  },
}));

vi.mock('motion/react', () => ({
  motion: {
    div: (props: Record<string, unknown>) => {
      const { children, initial, animate, transition, ...rest } = props as
        Record<string, unknown> & { children?: ReactNode };
      return <div {...rest}>{children}</div>;
    },
    button: (props: Record<string, unknown>) => {
      const { children, whileHover, whileTap, ...rest } = props as
        Record<string, unknown> & { children?: ReactNode };
      return <button {...rest}>{children}</button>;
    },
  },
}));

import { ProfileView } from './ProfileView';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let container: HTMLDivElement;
let root: Root;

beforeEach(() => {
  saveProfile.mockReset().mockResolvedValue(PROFILE);
  PROFILE.city = 'Pune';
  window.matchMedia = vi.fn().mockImplementation((query: string) => ({
    matches: false,
    media: query,
    onchange: null,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
    addListener: vi.fn(),
    removeListener: vi.fn(),
    dispatchEvent: vi.fn(),
  })) as unknown as typeof window.matchMedia;
  container = document.createElement('div');
  document.body.appendChild(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
});

async function renderView(): Promise<void> {
  await act(async () => {
    root.render(<ProfileView />);
  });
  await act(async () => {});
}

function click(element: Element | null | undefined): void {
  act(() => {
    element?.dispatchEvent(new MouseEvent('click', { bubbles: true }));
  });
}

async function submitForm(): Promise<void> {
  const form = container.querySelector('form');
  expect(form).not.toBeNull();
  await act(async () => {
    form?.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }));
  });
}

function setInputValue(input: Element | null, value: string): void {
  const setter = Object.getOwnPropertyDescriptor(
    window.HTMLInputElement.prototype,
    'value',
  )?.set;
  act(() => {
    setter?.call(input, value);
    input?.dispatchEvent(new Event('input', { bubbles: true }));
  });
}

function chipByText(group: Element | null, label: string): Element | undefined {
  return Array.from(group?.querySelectorAll('button') ?? []).find(
    (candidate) => candidate.textContent?.trim() === label,
  );
}

describe('profile editor', () => {
  it('renders diet as chips with the saved value selected', async () => {
    await renderView();
    const group = container.querySelector('[aria-label="Diet"]');
    expect(group).not.toBeNull();
    const chips = Array.from(group?.querySelectorAll('button') ?? []);
    expect(chips.map((chip) => chip.textContent?.trim())).toEqual([
      'Veg',
      'Jain',
      'Eggetarian',
      'Non-veg',
    ]);
    const eggetarian = chipByText(group, 'Eggetarian');
    const veg = chipByText(group, 'Veg');
    expect(eggetarian?.getAttribute('aria-pressed')).toBe('true');
    expect(veg?.getAttribute('aria-pressed')).toBe('false');
    click(veg);
    expect(veg?.getAttribute('aria-pressed')).toBe('true');
    expect(eggetarian?.getAttribute('aria-pressed')).toBe('false');
  });

  it('toggles allergen chips on click', async () => {
    await renderView();
    const group = container.querySelector('[aria-label="Allergens to avoid"]');
    expect(group).not.toBeNull();
    const soy = chipByText(group, 'soy');
    const dairy = chipByText(group, 'dairy');
    expect(soy?.getAttribute('aria-pressed')).toBe('true');
    expect(dairy?.getAttribute('aria-pressed')).toBe('false');
    click(dairy);
    expect(dairy?.getAttribute('aria-pressed')).toBe('true');
    click(soy);
    expect(soy?.getAttribute('aria-pressed')).toBe('false');
  });

  it('lists the six catalogue cities and preserves the saved city', async () => {
    await renderView();
    const select = container.querySelector('select');
    expect(select).not.toBeNull();
    const options = Array.from(select?.querySelectorAll('option') ?? []);
    expect(options.map((option) => option.textContent)).toEqual([
      'Bengaluru',
      'Chennai',
      'Delhi',
      'Hyderabad',
      'Mumbai',
      'Pune',
    ]);
    expect((select as HTMLSelectElement).value).toBe('Pune');
  });

  it('keeps the budget input numeric with the saved value', async () => {
    await renderView();
    const budget = container.querySelector('input[type="number"]');
    expect(budget).not.toBeNull();
    expect((budget as HTMLInputElement).value).toBe('500');
  });
});

describe('save payload parity', () => {
  it('sends the byte-identical PATCH payload after editing the form', async () => {
    await renderView();
    click(chipByText(container.querySelector('[aria-label="Diet"]'), 'Veg'));
    setInputValue(container.querySelector('input[maxlength="120"]'), 'Asha Verma');
    await submitForm();
    expect(saveProfile).toHaveBeenCalledTimes(1);
    const payload = saveProfile.mock.calls[0][0] as Record<string, unknown>;
    expect(JSON.stringify(payload)).toBe(
      JSON.stringify({
        display_name: 'Asha Verma',
        diet: 'veg',
        allergens: ['soy', 'shellfish'],
        city: 'Pune',
        default_budget_inr: 500,
        address_line: '12 MG Road',
      }),
    );
    expect(container.textContent).toContain('Profile saved.');
  });

  it('omits the city key when the stored city is empty', async () => {
    // An account created through the API can carry an empty city. The NOT
    // NULL guard then keeps the key out of the PATCH body entirely instead of
    // sending an explicit null or an empty string.
    PROFILE.city = '';
    await renderView();
    await submitForm();
    expect(saveProfile).toHaveBeenCalledTimes(1);
    const payload = saveProfile.mock.calls[0][0] as Record<string, unknown>;
    expect(JSON.stringify(payload)).toBe(
      JSON.stringify({
        display_name: 'Asha',
        diet: 'eggetarian',
        allergens: ['soy', 'shellfish'],
        default_budget_inr: 500,
        address_line: '12 MG Road',
      }),
    );
  });
});
