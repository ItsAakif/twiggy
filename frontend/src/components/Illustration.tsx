// Local illustration set for the redesign. Every scene is a static SVG file
// under assets/illustrations (see the README there for sources and license).
// Scenes render through <img> so no SVG markup is inlined into the DOM; a
// missing title keeps the image decorative with an empty alt.

import authHero from '../assets/illustrations/auth-hero.svg?url';
import browsing from '../assets/illustrations/browsing.svg?url';
import emptyCart from '../assets/illustrations/empty-cart.svg?url';
import emptyOrders from '../assets/illustrations/empty-orders.svg?url';
import errorScene from '../assets/illustrations/error.svg?url';
import noResults from '../assets/illustrations/no-results.svg?url';
import orderTracking from '../assets/illustrations/order-tracking.svg?url';
import plate from '../assets/illustrations/plate.svg?url';
import success from '../assets/illustrations/success.svg?url';

const SOURCES = {
  'auth-hero': authHero,
  browsing,
  'empty-cart': emptyCart,
  'empty-orders': emptyOrders,
  error: errorScene,
  'no-results': noResults,
  'order-tracking': orderTracking,
  success,
  plate,
} as const;

export type IllustrationName = keyof typeof SOURCES;

export interface IllustrationProps {
  name: IllustrationName;
  className?: string;
  title?: string;
}

export function Illustration({
  name,
  className,
  title = '',
}: IllustrationProps) {
  return <img src={SOURCES[name]} alt={title} className={className} />;
}
