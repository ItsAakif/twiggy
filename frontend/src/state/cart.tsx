// Cart state. The server is authoritative: every mutation returns the full
// CartView and replaces local state, and chat cart.updated events push straight in.
// Nothing here is optimistic, because a confirmation hash is bound to the server
// cart and a drifted local cart would mislead the bill.

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react';
import { cartApi } from '../api/endpoints';
import { toApiError } from '../api/http';
import type { CartView } from '../types';
import { useAuth } from './auth';

export interface CartError {
  code: string;
  message: string;
}

interface CartContextValue {
  cart: CartView | null;
  loading: boolean;
  error: CartError | null;
  refresh: () => Promise<void>;
  setCart: (cart: CartView) => void;
  addItem: (dishId: string, options?: { replaceCart?: boolean }) => Promise<CartView>;
  setQuantity: (dishId: string, quantity: number) => Promise<CartView>;
  removeItem: (dishId: string) => Promise<CartView>;
  clear: () => Promise<CartView>;
}

const CartContext = createContext<CartContextValue | null>(null);

export function CartProvider({ children }: { children: ReactNode }) {
  const { status } = useAuth();
  const [cart, setCartState] = useState<CartView | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<CartError | null>(null);

  const setCart = useCallback((next: CartView) => {
    setCartState(next);
    setError(null);
  }, []);

  const refresh = useCallback(async () => {
    setLoading(true);
    try {
      setCartState(await cartApi.get());
      setError(null);
    } catch (cause) {
      const apiError = toApiError(cause);
      setError({ code: apiError.code, message: apiError.message });
    } finally {
      setLoading(false);
    }
  }, []);

  // Load the cart once the session exists, and drop it on logout.
  useEffect(() => {
    if (status === 'authenticated') {
      void refresh();
    } else {
      setCartState(null);
      setError(null);
    }
  }, [status, refresh]);

  const run = useCallback(async (operation: () => Promise<CartView>) => {
    setError(null);
    try {
      const next = await operation();
      setCartState(next);
      return next;
    } catch (cause) {
      const apiError = toApiError(cause);
      setError({ code: apiError.code, message: apiError.message });
      throw apiError;
    }
  }, []);

  const addItem = useCallback(
    (dishId: string, options?: { replaceCart?: boolean }) =>
      run(() =>
        cartApi.addItem({
          dish_id: dishId,
          quantity: 1,
          replace_cart: options?.replaceCart ?? false,
        }),
      ),
    [run],
  );

  const setQuantity = useCallback(
    (dishId: string, quantity: number) =>
      run(() => cartApi.setQuantity(dishId, quantity)),
    [run],
  );

  const removeItem = useCallback(
    (dishId: string) => run(() => cartApi.removeItem(dishId)),
    [run],
  );

  const clear = useCallback(() => run(() => cartApi.clear()), [run]);

  const value = useMemo<CartContextValue>(
    () => ({
      cart,
      loading,
      error,
      refresh,
      setCart,
      addItem,
      setQuantity,
      removeItem,
      clear,
    }),
    [cart, loading, error, refresh, setCart, addItem, setQuantity, removeItem, clear],
  );

  return <CartContext.Provider value={value}>{children}</CartContext.Provider>;
}

export function useCart(): CartContextValue {
  const context = useContext(CartContext);
  if (!context) {
    throw new Error('useCart must be used inside CartProvider');
  }
  return context;
}
