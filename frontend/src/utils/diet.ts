// Display-only mirror of the server diet matrix and allergen matching, used to
// annotate menu rows with "outside your diet" and "on your allergen list".
// The guardrail itself is enforced server-side on every write; this module never
// decides whether an action is allowed, it only explains the data on screen.

import type { VegType } from '../types';

export function dietAllows(
  diet: string,
  vegType: VegType,
  jainFriendly: boolean,
): boolean {
  switch (diet) {
    case 'veg':
      return vegType === 'veg';
    case 'jain':
      return vegType === 'veg' && jainFriendly;
    case 'eggetarian':
      return vegType === 'veg' || vegType === 'egg';
    case 'nonveg':
      return true;
    default:
      return true;
  }
}

export function allergenIntersection(
  profileAllergens: ReadonlyArray<string>,
  dishAllergens: ReadonlyArray<string>,
): string[] {
  const mine = new Set(profileAllergens.map((item) => item.trim().toLowerCase()));
  return dishAllergens.filter((item) => mine.has(item.trim().toLowerCase()));
}
