// Menu view: veg/egg/non-veg markers, allergen chips, spice level, price, ETA and
// safe-for-me annotations derived from the profile (display only; the server
// enforces the guardrails on every write). The restaurant description is untrusted
// data (the dataset hides prompt injections in it), so it renders as plain text
// only, never as instructions.

import { useEffect, useState } from 'react';
import { catalogApi } from '../api/endpoints';
import { toApiError } from '../api/http';
import {
  AllergenChip,
  DietMarker,
  JainLabel,
  OpenStatus,
  RatingBadge,
  SpiceLabel,
} from '../components/markers';
import { Button, ErrorText, StateText } from '../components/ui';
import { useAuth } from '../state/auth';
import { useCart } from '../state/cart';
import type { DishHit, MenuResponse } from '../types';
import { allergenIntersection, dietAllows } from '../utils/diet';
import { formatEta } from '../utils/format';
import { formatInr } from '../utils/money';

interface LineError {
  dishId: string;
  code: string;
  message: string;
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
    return <StateText>Loading menu...</StateText>;
  }

  if (error || !menu) {
    return (
      <div className="stack">
        <ErrorText message={error ?? 'The menu could not be loaded.'} />
        <div>
          <Button variant="secondary" onClick={onBack}>
            Back to results
          </Button>
        </div>
      </div>
    );
  }

  const { restaurant, dishes } = menu;
  const profileAllergens = profile?.allergens ?? [];
  const profileDiet = profile?.diet ?? 'nonveg';

  return (
    <section aria-label={`Menu of ${restaurant.name}`}>
      <div className="row mb-base">
        <Button variant="secondary" className="btn-small" onClick={onBack}>
          Back to results
        </Button>
      </div>

      <div className="card stack mb-base">
        <div className="restaurant-card-top">
          <h1 className="headline-md">{restaurant.name}</h1>
          <RatingBadge rating={restaurant.rating} />
        </div>
        <p className="body-sm muted">
          {restaurant.cuisine}, {restaurant.city}. Open hours {restaurant.open_hours}.
        </p>
        <div className="restaurant-card-meta">
          <span className="eta tnum">{formatEta(restaurant.eta_minutes)}</span>
          <span className="body-sm muted tnum">{restaurant.distance_km.toFixed(1)} km</span>
          <OpenStatus orderable={restaurant.orderable} />
        </div>
        {restaurant.description ? (
          <p className="body-sm muted">{restaurant.description}</p>
        ) : null}
        {menu.warnings.map((warning, index) => (
          <p key={index} className="warning-text">
            {typeof warning.message === 'string' ? warning.message : 'This restaurant needs attention.'}
          </p>
        ))}
      </div>

      <h2 className="headline-sm section-title">
        Menu ({dishes.length} {dishes.length === 1 ? 'dish' : 'dishes'})
      </h2>

      <div className="dish-list">
        {dishes.map((dish) => {
          const myAllergens = allergenIntersection(profileAllergens, dish.allergens);
          const allowed = dietAllows(profileDiet, dish.veg_type, dish.jain_friendly);
          const error = lineError && lineError.dishId === dish.dish_id ? lineError : null;
          return (
            <article key={dish.dish_id} className="card dish-row">
              <div className="dish-top">
                <div className="stack stack-gap-xs">
                  <span className="dish-name-row">
                    <DietMarker vegType={dish.veg_type} />
                    <span className="title-md">{dish.name}</span>
                    {dish.jain_friendly ? <JainLabel /> : null}
                  </span>
                  <span className="dish-meta">
                    <SpiceLabel level={dish.spice_level} />
                    <span className="eta tnum">{formatEta(dish.eta_minutes)}</span>
                    <span className="hint tnum">Prep {dish.prep_minutes} min</span>
                    <span className="hint tnum">Rated {dish.rating.toFixed(1)}</span>
                  </span>
                </div>
                <span className="price tnum">{formatInr(dish.price_inr)}</span>
              </div>

              {dish.allergens.length > 0 ? (
                <span className="dish-meta">
                  {dish.allergens.map((allergen) => (
                    <AllergenChip
                      key={allergen}
                      allergen={allergen}
                      onYourList={myAllergens.includes(allergen)}
                    />
                  ))}
                </span>
              ) : null}

              {!allowed ? (
                <p className="diet-warning">Outside your {profileDiet} diet. The order would be refused.</p>
              ) : null}

              {error ? (
                <div className="stack stack-gap-sm">
                  <ErrorText message={error.message} />
                  {error.code === 'cart_restaurant_conflict' ? (
                    <div>
                      <Button
                        variant="secondary"
                        className="btn-small"
                        disabled={busyDish === dish.dish_id}
                        onClick={() => void onAdd(dish, true)}
                      >
                        Replace cart with this dish
                      </Button>
                    </div>
                  ) : null}
                </div>
              ) : null}

              <div className="dish-actions">
                <span className="hint">
                  {dish.orderable ? 'Available to order' : 'Not orderable right now'}
                </span>
                <Button
                  variant="primary"
                  className="btn-small"
                  disabled={busyDish === dish.dish_id || !dish.orderable}
                  onClick={() => void onAdd(dish, false)}
                >
                  Add to cart, {formatInr(dish.price_inr)}
                </Button>
              </div>
            </article>
          );
        })}
      </div>
    </section>
  );
}
