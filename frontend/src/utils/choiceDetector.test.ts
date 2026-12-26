import { describe, expect, it } from 'vitest';
import { detectChoiceOptions } from './choiceDetector';

describe('detectChoiceOptions positive corpus', () => {
  it('parses an English either-or question with a lead-in', () => {
    expect(
      detectChoiceOptions('Would you like to order from Tadka Junction 29 or Dosa House 41?'),
    ).toEqual(['Tadka Junction 29', 'Dosa House 41']);
  });

  it('parses a comma list with a colon lead-in', () => {
    expect(detectChoiceOptions('Pick one: poha, idli or upma?')).toEqual([
      'poha',
      'idli',
      'upma',
    ]);
  });

  it('parses a Hinglish ya question', () => {
    expect(detectChoiceOptions('Kya loge, poha ya idli?')).toEqual(['poha', 'idli']);
  });

  it('parses a Hinglish ya phir question', () => {
    expect(detectChoiceOptions('Batao, thali ya biryani ya phir dosa?')).toEqual([
      'thali',
      'biryani',
      'dosa',
    ]);
  });

  it('parses a bare X or Y question', () => {
    expect(detectChoiceOptions('poha or idli?')).toEqual(['poha', 'idli']);
  });

  it('parses a would-you-like question without a from boundary', () => {
    expect(detectChoiceOptions('Would you like poha or idli?')).toEqual(['poha', 'idli']);
  });
});

describe('detectChoiceOptions fail-safe corpus', () => {
  it('returns no options for an ordinary statement', () => {
    expect(detectChoiceOptions('Your order is on the way.')).toEqual([]);
  });

  it('returns no options for a single question without options', () => {
    expect(detectChoiceOptions('What would you like?')).toEqual([]);
  });

  it('returns no options for an empty string', () => {
    expect(detectChoiceOptions('')).toEqual([]);
    expect(detectChoiceOptions('   ')).toEqual([]);
  });

  it('returns no options when the question mark is missing', () => {
    expect(detectChoiceOptions('poha or idli')).toEqual([]);
  });

  it('returns no options for nested or ambiguous prose', () => {
    expect(
      detectChoiceOptions(
        'I think you would like the dosa or maybe the idli, but I am not sure what you want?',
      ),
    ).toEqual([]);
    expect(
      detectChoiceOptions(
        'You could pick the dosa or the idli, depending on what you feel like eating today?',
      ),
    ).toEqual([]);
  });

  it('returns no options for very long messages', () => {
    const long =
      'Would you like to order from ' + 'Tadka Junction '.repeat(20) + 'or Dosa House?';
    expect(long.length).toBeGreaterThan(300);
    expect(detectChoiceOptions(long)).toEqual([]);
  });

  it('returns no options for digits-only options', () => {
    expect(detectChoiceOptions('Pick 1 or 2?')).toEqual([]);
    expect(detectChoiceOptions('1 or 2?')).toEqual([]);
  });

  it('returns no options when both language delimiters appear', () => {
    expect(detectChoiceOptions('Kya loge, poha ya idli or upma?')).toEqual([]);
  });

  it('returns no options when there are more than five choices', () => {
    expect(detectChoiceOptions('a or b or c or d or e or f?')).toEqual([]);
  });

  it('returns no options for markup-shaped labels', () => {
    expect(
      detectChoiceOptions('Would you like <img src=x> or <script>alert(1)</script>?'),
    ).toEqual([]);
  });

  it('returns no options when an alternative is clause-shaped', () => {
    expect(
      detectChoiceOptions('Would you like plain naan or should I add butter naan?'),
    ).toEqual([]);
    expect(
      detectChoiceOptions('Would you like to add a dessert, a drink or both?'),
    ).toEqual([]);
  });
});
