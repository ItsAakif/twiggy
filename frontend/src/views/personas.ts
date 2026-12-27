// One-click practice accounts for the landing page. Each persona is a profile
// POSTed to /api/eval/token, the contract endpoint that mints a fresh throwaway
// user, so a visitor tries the app as a real per-user session without signing
// up. The four profiles cover every diet in the contract vocabulary, three
// allergens, four cities and different budgets. Names and combinations are our
// own; allergen strings must stay inside the dataset vocabulary
// (dairy, egg, gluten, peanut, shellfish, soy, tree_nut).

import type { EvalTokenRequest } from '../types';

export interface Persona {
  id: string;
  name: string;
  city: string;
  /** One line, written the way the profile reads back inside the app. */
  blurb: string;
  /** Avatar background; the initial sits on it in white. */
  accent: string;
  profile: EvalTokenRequest;
}

export const PERSONAS: Persona[] = [
  {
    id: 'riya',
    name: 'Riya',
    city: 'Chennai',
    blurb: 'Vegetarian, allergic to dairy, Chennai, ₹400 budget',
    accent: '#0F766E',
    profile: { diet: 'veg', allergens: ['dairy'], city: 'Chennai', budget: 400 },
  },
  {
    id: 'kabir',
    name: 'Kabir',
    city: 'Delhi',
    blurb: 'Jain (no onion, garlic or root vegetables), Delhi, ₹600 budget',
    accent: '#4F46E5',
    profile: { diet: 'jain', allergens: [], city: 'Delhi', budget: 600 },
  },
  {
    id: 'sana',
    name: 'Sana',
    city: 'Mumbai',
    blurb: 'Non-vegetarian, avoids shellfish, Mumbai, ₹1,500 budget',
    accent: '#BE185D',
    profile: { diet: 'nonveg', allergens: ['shellfish'], city: 'Mumbai', budget: 1500 },
  },
  {
    id: 'dev',
    name: 'Dev',
    city: 'Pune',
    blurb: 'Eggetarian, allergic to gluten, Pune, ₹350 budget',
    accent: '#B45309',
    profile: { diet: 'eggetarian', allergens: ['gluten'], city: 'Pune', budget: 350 },
  },
];
