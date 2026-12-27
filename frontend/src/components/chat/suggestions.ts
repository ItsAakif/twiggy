// Suggestion card data for the chat empty state. Every card message is a real
// order-intent text sent through the existing send path, so a card click is
// byte-identical to typing the same string. The surprise card uses the exact
// allowlisted phrase "surprise me" so the backend's deterministic time-of-day
// seeding engages; the quick chips prefer allowlisted phrases for the same
// reason (backend app/agent/timeofday.py SUGGESTION_PHRASES).

import { formatInr } from '../../utils/money';

export interface Suggestion {
  id: string;
  title: string;
  subtitle: string;
  message: string;
}

export const DEFAULT_BUDGET_INR = 300;

export function buildSuggestions(diet: string | null, budget: number | null): Suggestion[] {
  const limit = budget ?? DEFAULT_BUDGET_INR;
  // Only an explicit nonveg profile gets nonveg copy; veg, jain, eggetarian
  // and an unknown diet all fall back to the veg copy, which is safe for
  // every one of them because the profile diet scopes the search anyway.
  const nonveg = diet === 'nonveg';
  return [
    {
      id: 'surprise',
      title: 'Surprise me',
      subtitle: 'Genie picks for you',
      message: 'surprise me',
    },
    {
      id: 'budget',
      title: 'Within budget',
      subtitle: `A full meal under ${formatInr(limit)}`,
      message: `something good under ₹${limit}`,
    },
    nonveg
      ? {
          id: 'biryani',
          title: 'Biryani night',
          subtitle: 'Chicken and mutton biryani',
          message: 'chicken biryani',
        }
      : {
          id: 'south',
          title: 'South Indian',
          subtitle: 'Dosa, idli and vada',
          message: 'veg dosa or idli',
        },
    nonveg
      ? {
          id: 'spicy',
          title: 'Something spicy',
          subtitle: 'Kebabs and curries',
          message: 'something spicy with chicken',
        }
      : {
          id: 'spicy',
          title: 'Something spicy',
          subtitle: 'Chaat, pakora and rolls',
          message: 'something spicy and veg',
        },
  ];
}

// One-tap phrases for the empty state. All four are exact allowlist entries,
// so each one engages the deterministic suggestion seeding.
export const QUICK_CHIPS: string[] = [
  'kuch acha batao',
  'what do you recommend',
  'what should i eat',
  'surprise me',
];
