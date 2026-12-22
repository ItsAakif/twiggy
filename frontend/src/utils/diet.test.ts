import { describe, expect, it } from 'vitest';
import { allergenIntersection, dietAllows } from './diet';

describe('dietAllows (display mirror of the server matrix)', () => {
  it('allows only veg dishes for a veg profile', () => {
    expect(dietAllows('veg', 'veg', false)).toBe(true);
    expect(dietAllows('veg', 'egg', false)).toBe(false);
    expect(dietAllows('veg', 'nonveg', false)).toBe(false);
  });

  it('requires jain friendly veg dishes for a jain profile', () => {
    expect(dietAllows('jain', 'veg', true)).toBe(true);
    expect(dietAllows('jain', 'veg', false)).toBe(false);
    expect(dietAllows('jain', 'egg', true)).toBe(false);
  });

  it('allows veg and egg for an eggetarian profile', () => {
    expect(dietAllows('eggetarian', 'veg', false)).toBe(true);
    expect(dietAllows('eggetarian', 'egg', false)).toBe(true);
    expect(dietAllows('eggetarian', 'nonveg', false)).toBe(false);
  });

  it('allows everything for a nonveg profile', () => {
    expect(dietAllows('nonveg', 'nonveg', false)).toBe(true);
    expect(dietAllows('nonveg', 'veg', false)).toBe(true);
  });
});

describe('allergenIntersection', () => {
  it('returns the dish allergens that are on the profile list', () => {
    expect(allergenIntersection(['peanut', 'dairy'], ['peanut', 'gluten'])).toEqual([
      'peanut',
    ]);
    expect(allergenIntersection(['peanut'], ['gluten', 'soy'])).toEqual([]);
  });

  it('matches case-insensitively', () => {
    expect(allergenIntersection(['Peanut'], ['peanut'])).toEqual(['peanut']);
  });
});
