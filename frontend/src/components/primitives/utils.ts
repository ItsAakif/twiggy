// Class name joiner for the primitives: clsx for conditional composition,
// tailwind-merge so overrides from className win over base styles.

import { clsx, type ClassValue } from 'clsx';
import { twMerge } from 'tailwind-merge';

export function cn(...inputs: ClassValue[]): string {
  return twMerge(clsx(inputs));
}
