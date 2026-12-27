// Greeting utility tests. The buckets mirror the backend timeofday.py edges
// (05-11 morning, 11-16 afternoon, 16-21 evening, 21-05 night, IST), so the
// boundary hours are pinned exactly, including both sides of every edge.

import { describe, expect, it } from 'vitest';
import { bucketForHour, currentIstHour, greetingForHour } from './greeting';

describe('bucketForHour boundaries', () => {
  it('maps the boundary hours to the backend buckets', () => {
    expect(bucketForHour(4)).toBe('night');
    expect(bucketForHour(5)).toBe('morning');
    expect(bucketForHour(10)).toBe('morning');
    expect(bucketForHour(11)).toBe('afternoon');
    expect(bucketForHour(15)).toBe('afternoon');
    expect(bucketForHour(16)).toBe('evening');
    expect(bucketForHour(20)).toBe('evening');
    expect(bucketForHour(21)).toBe('night');
    expect(bucketForHour(23)).toBe('night');
    expect(bucketForHour(0)).toBe('night');
  });
});

describe('greetingForHour', () => {
  it('produces a non-empty, bucket-correct headline for every bucket', () => {
    const cases: [number, string, string][] = [
      [7, 'morning', 'Good morning'],
      [13, 'afternoon', 'Good afternoon'],
      [18, 'evening', 'Good evening'],
      [23, 'night', 'Still up'],
    ];
    for (const [hour, bucket, prefix] of cases) {
      const greeting = greetingForHour(hour);
      expect(greeting.bucket).toBe(bucket);
      expect(greeting.headline.length).toBeGreaterThan(0);
      expect(greeting.headline.startsWith(prefix)).toBe(true);
      expect(greeting.headline).toContain('hungry');
    }
  });

  it('greets by name when a profile name is given', () => {
    expect(greetingForHour(9, 'Asha').headline).toBe(
      'Good morning, Asha. What are you hungry for?',
    );
    expect(greetingForHour(23, 'Asha').headline).toBe(
      'Still up, Asha? What are you hungry for?',
    );
  });

  it('treats a blank profile name as no name', () => {
    expect(greetingForHour(9, '  ').headline).toBe(
      'Good morning. What are you hungry for?',
    );
    expect(greetingForHour(9, null).headline).toBe(
      'Good morning. What are you hungry for?',
    );
  });
});

describe('currentIstHour', () => {
  it('returns an integer hour in the 0 to 23 range', () => {
    const hour = currentIstHour();
    expect(Number.isInteger(hour)).toBe(true);
    expect(hour).toBeGreaterThanOrEqual(0);
    expect(hour).toBeLessThanOrEqual(23);
  });

  it('reads the requested instant in the Asia/Kolkata timezone', () => {
    // 2026-12-27T04:00:00Z is 09:30 IST, so the IST hour is 9.
    const hour = currentIstHour(new Date('2026-12-27T04:00:00Z'));
    expect(hour).toBe(9);
  });
});
