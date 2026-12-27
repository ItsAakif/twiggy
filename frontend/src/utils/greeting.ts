// Time-of-day greeting for the chat empty state. The buckets mirror the
// backend app/agent/timeofday.py edges exactly (05-11 morning, 11-16
// afternoon, 16-21 evening, 21-05 night), so the hero greets from the same
// moment the suggestion seeding uses. Every catalogue city keeps IST, so the
// current hour is read in Asia/Kolkata rather than the browser timezone.

export type GreetingBucket = 'morning' | 'afternoon' | 'evening' | 'night';

export interface Greeting {
  bucket: GreetingBucket;
  headline: string;
}

export function bucketForHour(hour: number): GreetingBucket {
  if (hour >= 5 && hour < 11) {
    return 'morning';
  }
  if (hour >= 11 && hour < 16) {
    return 'afternoon';
  }
  if (hour >= 16 && hour < 21) {
    return 'evening';
  }
  return 'night';
}

export function greetingForHour(hour: number, profileName?: string | null): Greeting {
  const bucket = bucketForHour(hour);
  const trimmed = profileName?.trim() ?? '';
  const name = trimmed ? `, ${trimmed}` : '';
  switch (bucket) {
    case 'morning':
      return { bucket, headline: `Good morning${name}. What are you hungry for?` };
    case 'afternoon':
      return { bucket, headline: `Good afternoon${name}. What are you hungry for?` };
    case 'evening':
      return { bucket, headline: `Good evening${name}. What are you hungry for?` };
    case 'night':
      return { bucket, headline: `Still up${name}? What are you hungry for?` };
  }
}

// hourCycle h23 keeps midnight at 0 instead of 24 on ICU versions that
// default hour12: false to an h24 cycle.
export function currentIstHour(now: Date = new Date()): number {
  const parts = new Intl.DateTimeFormat('en-GB', {
    timeZone: 'Asia/Kolkata',
    hour: 'numeric',
    hourCycle: 'h23',
  }).formatToParts(now);
  const hour = parts.find((part) => part.type === 'hour')?.value ?? '0';
  return Number(hour) % 24;
}
