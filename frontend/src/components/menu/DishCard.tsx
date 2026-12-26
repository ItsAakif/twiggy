// Presentational dish card for the menu: the veg marker, name, spice and prep
// meta, rating, price, and the add button. Extra per-dish content (allergen
// chips, diet warnings, line errors) renders through children, and the busy
// state disables the add button while the cart write is in flight.

import type { ReactNode } from 'react';
import type { DishHit } from '../../types';
import { spiceLabel, vegTypeLabel } from '../../utils/format';
import { formatInr } from '../../utils/money';
import { Badge, Button, Card } from '../primitives';

function vegTone(vegType: DishHit['veg_type']): 'veg' | 'nonveg' | 'warn' {
  if (vegType === 'veg') {
    return 'veg';
  }
  if (vegType === 'nonveg') {
    return 'nonveg';
  }
  return 'warn';
}

export function DishCard({
  dish,
  onAdd,
  busy = false,
  children,
}: {
  dish: DishHit;
  onAdd: () => void;
  busy?: boolean;
  children?: ReactNode;
}) {
  return (
    <Card className="flex flex-col gap-3 p-4" data-testid="dish-card">
      <div className="flex items-start justify-between gap-3">
        <div className="flex min-w-0 flex-col gap-1">
          <div className="flex flex-wrap items-center gap-2">
            <Badge tone={vegTone(dish.veg_type)}>{vegTypeLabel(dish.veg_type)}</Badge>
            <span className="text-base font-semibold text-[var(--text)]">{dish.name}</span>
            {dish.jain_friendly ? <Badge tone="veg">Jain friendly</Badge> : null}
          </div>
          <p className="text-sm text-[var(--text-muted)]">
            Spice {spiceLabel(dish.spice_level)} ({dish.spice_level}/5), prep{' '}
            {dish.prep_minutes} min, rated {dish.rating.toFixed(1)}
          </p>
        </div>
        <p className="shrink-0 text-base font-semibold tabular-nums text-[var(--text)]">
          {formatInr(dish.price_inr)}
        </p>
      </div>
      {children}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="text-xs text-[var(--text-muted)]">
          {dish.orderable ? 'Available to order' : 'Not orderable right now'}
        </span>
        <Button
          variant="primary"
          size="sm"
          disabled={busy || !dish.orderable}
          onClick={onAdd}
        >
          Add to cart, {formatInr(dish.price_inr)}
        </Button>
      </div>
    </Card>
  );
}
