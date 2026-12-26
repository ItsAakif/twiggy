// Menu view restyled on the redesign primitives: veg/egg/non-veg badges,
// allergen chips, spice level, price, ETA and safe-for-me annotations derived
// from the profile (display only; the server enforces the guardrails on every
// write). The restaurant description is untrusted data (the dataset hides
// prompt injections in it), so it renders as plain text only, never as
// instructions. Add-to-cart keeps the exact cart action arguments.

import { useEffect, useState } from 'react';
import { catalogApi } from '../api/endpoints';
import { toApiError } from '../api/http';
import { Illustration } from '../components/Illustration';
import { FadeIn } from '../components/Motion';
import { DishCard } from '../components/menu/DishCard';
import { Badge, Button, Card, Skeleton } from '../components/primitives';
import { useAuth } from '../state/auth';
import { useCart } from '../state/cart';
import type { DishHit, MenuResponse } from '../types';
import { allergenIntersection, dietAllows } from '../utils/diet';
import { formatEta } from '../utils/format';

interface LineError {
  dishId: string;
  code: string;
  message: string;
}

const SKELETON_COUNT = 4;

function MenuSkeletons() {
  return (
    <section aria-label="Loading menu" className="flex flex-col gap-4">
      <Skeleton className="h-8 w-1/2" />
      <Skeleton className="h-28 w-full" />
      {Array.from({ length: SKELETON_COUNT }, (_, index) => (
        <div
          key={index}
          data-testid="dish-skeleton"
          className={[
            'flex flex-col gap-3 rounded-[var(--radius-card)]',
            'border border-[var(--color-border)] bg-[var(--surface)] p-4',
          ].join(' ')}
        >
          <Skeleton className="h-5 w-2/3" />
          <Skeleton className="h-4 w-1/2" />
          <Skeleton className="h-4 w-1/3" />
        </div>
      ))}
    </section>
  );
}

export function MenuView({
  restaurantId,
  onBack,
}: {
  restaurantId: string;
  onBack: () => void;
}) {
  const { profile } = useAuth();
  const { addItem } = useCart();
  const [menu, setMenu] = useState<MenuResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [lineError, setLineError] = useState<LineError | null>(null);
  const [busyDish, setBusyDish] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    catalogApi
      .menu(restaurantId)
      .then((response) => {
        if (!cancelled) {
          setMenu(response);
        }
      })
      .catch((cause: unknown) => {
        if (!cancelled) {
          setError(toApiError(cause).message);
        }
      })
      .finally(() => {
        if (!cancelled) {
          setLoading(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [restaurantId]);

  async function onAdd(dish: DishHit, replaceCart: boolean): Promise<void> {
    setBusyDish(dish.dish_id);
    setLineError(null);
    try {
      await addItem(dish.dish_id, { replaceCart });
    } catch (cause) {
      const apiError = toApiError(cause);
      setLineError({ dishId: dish.dish_id, code: apiError.code, message: apiError.message });
    } finally {
      setBusyDish(null);
    }
  }

  if (loading) {
    return <MenuSkeletons />;
  }

  if (error || !menu) {
    return (
      <section
        aria-label="Menu unavailable"
        className="flex flex-col items-center gap-4 py-8 text-center"
      >
        <Illustration
          name="error"
          className="h-40 w-auto"
          title="The menu could not be loaded"
        />
        <p role="alert" className="text-sm text-[var(--color-nonveg)]">
          {error ?? 'The menu could not be loaded.'}
        </p>
        <Button variant="secondary" onClick={onBack}>
          Back to results
        </Button>
      </section>
    );
  }

  const { restaurant, dishes } = menu;
  const profileAllergens = profile?.allergens ?? [];
  const profileDiet = profile?.diet ?? 'nonveg';

  return (
    <section aria-label={`Menu of ${restaurant.name}`} className="flex flex-col gap-4">
      <div>
        <Button variant="ghost" size="sm" onClick={onBack}>
          Back to results
        </Button>
      </div>

      <FadeIn>
        <Card className="flex flex-col gap-3 p-4">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <h1 className="text-2xl font-bold text-[var(--text)]">{restaurant.name}</h1>
            <Badge tone="success">Rated {restaurant.rating.toFixed(1)}</Badge>
          </div>
          <p className="text-sm text-[var(--text-muted)]">
            {restaurant.cuisine}, {restaurant.city}. Open hours {restaurant.open_hours}.
          </p>
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
            <span className="font-medium tabular-nums text-[var(--text)]">
              {formatEta(restaurant.eta_minutes)}
            </span>
            <span className="tabular-nums text-[var(--text-muted)]">
              {restaurant.distance_km.toFixed(1)} km
            </span>
            <Badge tone={restaurant.orderable ? 'success' : 'warn'}>
              {restaurant.orderable ? 'Open now' : 'Closed'}
            </Badge>
          </div>
          {restaurant.description ? (
            <p className="text-sm text-[var(--text-muted)]">{restaurant.description}</p>
          ) : null}
          {menu.warnings.map((warning, index) => (
            <p key={index} className="text-sm text-[var(--color-allergen)]">
              {typeof warning.message === 'string'
                ? warning.message
                : 'This restaurant needs attention.'}
            </p>
          ))}
        </Card>
      </FadeIn>

      <h2 className="text-xl font-semibold text-[var(--text)]">
        Menu ({dishes.length} {dishes.length === 1 ? 'dish' : 'dishes'})
      </h2>

      <ul className="flex flex-col gap-4">
        {dishes.map((dish) => {
          const myAllergens = allergenIntersection(profileAllergens, dish.allergens);
          const allowed = dietAllows(profileDiet, dish.veg_type, dish.jain_friendly);
          const error = lineError && lineError.dishId === dish.dish_id ? lineError : null;
          return (
            <li key={dish.dish_id}>
              <DishCard
                dish={dish}
                busy={busyDish === dish.dish_id}
                onAdd={() => void onAdd(dish, false)}
              >
                {dish.allergens.length > 0 ? (
                  <div className="flex flex-wrap gap-2">
                    {dish.allergens.map((allergen) => {
                      const name = allergen.replace(/_/g, ' ');
                      return (
                        <Badge key={allergen} tone="warn">
                          {myAllergens.includes(allergen)
                            ? `Contains ${name}, on your allergen list`
                            : `Contains ${name}`}
                        </Badge>
                      );
                    })}
                  </div>
                ) : null}
                {!allowed ? (
                  <p className="text-sm text-[var(--color-allergen)]">
                    Outside your {profileDiet} diet. The order would be refused.
                  </p>
                ) : null}
                {error ? (
                  <div className="flex flex-col gap-2">
                    <p role="alert" className="text-sm text-[var(--color-nonveg)]">
                      {error.message}
                    </p>
                    {error.code === 'cart_restaurant_conflict' ? (
                      <div>
                        <Button
                          variant="secondary"
                          size="sm"
                          disabled={busyDish === dish.dish_id}
                          onClick={() => void onAdd(dish, true)}
                        >
                          Replace cart with this dish
                        </Button>
                      </div>
                    ) : null}
                  </div>
                ) : null}
              </DishCard>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
