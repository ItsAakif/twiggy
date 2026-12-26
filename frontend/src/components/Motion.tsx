// Motion wrappers for the redesign. FadeIn enters content with a short fade
// and lift, Pressable adds hover and press feedback. Both drop every animation
// prop when the user prefers reduced motion, through the shared useMediaQuery
// hook. Durations stay inside the 100 to 300ms motion band from the tokens.

import type { ReactNode } from 'react';
import { motion } from 'motion/react';
import { useMediaQuery } from '../utils/useMediaQuery';

const REDUCED_MOTION_QUERY = '(prefers-reduced-motion: reduce)';

export interface FadeInProps {
  delay?: number;
  children: ReactNode;
}

export function FadeIn({ delay = 0, children }: FadeInProps) {
  const reduced = useMediaQuery(REDUCED_MOTION_QUERY);
  if (reduced) {
    return <div>{children}</div>;
  }
  return (
    <motion.div
      initial={{ opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.25, delay, ease: 'easeOut' }}
    >
      {children}
    </motion.div>
  );
}

export interface PressableProps {
  onClick?: () => void;
  className?: string;
  children: ReactNode;
}

export function Pressable({ onClick, className, children }: PressableProps) {
  const reduced = useMediaQuery(REDUCED_MOTION_QUERY);
  if (reduced) {
    return (
      <button type="button" className={className} onClick={onClick}>
        {children}
      </button>
    );
  }
  return (
    <motion.button
      type="button"
      className={className}
      onClick={onClick}
      whileHover={{ scale: 1.02 }}
      whileTap={{ scale: 0.97 }}
      transition={{ duration: 0.1 }}
    >
      {children}
    </motion.button>
  );
}
