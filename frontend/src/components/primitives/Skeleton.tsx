// Skeleton primitive for the redesign: a shimmer placeholder block. The pulse
// animation is disabled under prefers-reduced-motion.

import { cn } from './utils';

export interface SkeletonProps {
  className?: string;
}

export function Skeleton({ className }: SkeletonProps) {
  return (
    <div
      aria-hidden="true"
      className={cn(
        [
          'animate-pulse rounded-[var(--radius-md)]',
          'bg-[var(--surface-muted)] motion-reduce:animate-none',
        ].join(' '),
        className,
      )}
    />
  );
}
