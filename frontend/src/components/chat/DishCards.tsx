// Suggestion cards under a genie answer: one card per dish the turn searched,
// carrying the FSSAI diet marker, price and restaurant, with an Add button
// that puts the dish in the cart through the same cart store the panel uses.
// The dishes arrive as an additive field on the answer's message.end, so
// answers without searches render exactly as before.

import { useState } from 'react';
import { useCart } from '../../state/cart';
import type { DishCard } from '../../types';
import { DietMarker } from '../markers';
import { Button } from '../primitives';

export function DishCards({ dishes }: { dishes: DishCard[] }) {
  const { addItem } = useCart();
  const [added, setAdded] = useState<Record<string, boolean>>({});
  const [pending, setPending] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function add(dish: DishCard): Promise<void> {
    setError(null);
    setPending(dish.dish_id);
    try {
      await addItem(dish.dish_id);
      setAdded((current) => ({ ...current, [dish.dish_id]: true }));
    } catch {
      setError('Could not add that dish. Try again.');
    } finally {
      setPending(null);
    }
  }

  return (
    <div className="mt-2 flex flex-col gap-2" role="list" aria-label="Suggested dishes">
      {dishes.map((dish) => (
        <div
          key={dish.dish_id}
          role="listitem"
          className={[
            'flex items-center gap-3 rounded-[var(--radius-card)] border p-3',
            'border-[var(--color-border)] bg-[var(--surface)]',
          ].join(' ')}
        >
          <DietMarker vegType={dish.veg_type} />
          <div className="min-w-0 flex-1">
            <p className="truncate text-sm font-semibold text-[var(--text)]">{dish.name}</p>
            <p className="truncate text-xs text-[var(--text-muted)]">
              {dish.restaurant_name} · ₹{dish.price_inr}
            </p>
          </div>
          <Button
            variant={added[dish.dish_id] ? 'secondary' : 'primary'}
            size="sm"
            disabled={pending === dish.dish_id || added[dish.dish_id]}
            onClick={() => void add(dish)}
            aria-label={`Add ${dish.name} to cart`}
          >
            {added[dish.dish_id] ? 'Added' : pending === dish.dish_id ? 'Adding' : 'Add'}
          </Button>
        </div>
      ))}
      {error ? (
        <p role="alert" className="text-xs text-[var(--color-allergen)]">
          {error}
        </p>
      ) : null}
    </div>
  );
}
