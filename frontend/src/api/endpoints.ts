// Endpoint functions, one per REST route the frontend consumes. Paths and payload
// field names mirror the backend routers exactly.

import { API_BASE, apiFetch, type Query } from './http';
import type {
  AddItemRequest,
  CartView,
  CitiesResponse,
  ConfirmationView,
  DishSearchResponse,
  EvalTokenRequest,
  HealthResponse,
  LoginRequest,
  MenuResponse,
  OrderView,
  ProfileResponse,
  ProfileUpdateRequest,
  RestaurantHit,
  RestaurantSearchResponse,
  SignupRequest,
  StatusResponse,
  TokenResponse,
} from '../types';

export const authApi = {
  signup: (body: SignupRequest) =>
    apiFetch<TokenResponse>(API_BASE, '/api/auth/signup', { method: 'POST', body }),
  login: (body: LoginRequest) =>
    apiFetch<TokenResponse>(API_BASE, '/api/auth/login', { method: 'POST', body }),
  me: (signal?: AbortSignal) =>
    apiFetch<ProfileResponse>(API_BASE, '/api/auth/me', { signal }),
  updateMe: (body: ProfileUpdateRequest) =>
    apiFetch<ProfileResponse>(API_BASE, '/api/auth/me', { method: 'PATCH', body }),
  // One-click practice account: a fresh user with the posted profile, the
  // same contract endpoint the evaluators' automated tests use. The signal
  // lets the landing page cancel a long cold-start wait.
  evalToken: (body: EvalTokenRequest, signal?: AbortSignal) =>
    apiFetch<TokenResponse>(API_BASE, '/api/eval/token', { method: 'POST', body, signal }),
};

export const catalogApi = {
  cities: () => apiFetch<CitiesResponse>(API_BASE, '/api/cities'),
  restaurants: (query: Query) =>
    apiFetch<RestaurantSearchResponse>(API_BASE, '/api/restaurants', { query }),
  restaurant: (restaurantId: string, query?: Query) =>
    apiFetch<RestaurantHit>(
      API_BASE,
      `/api/restaurants/${encodeURIComponent(restaurantId)}`,
      { query },
    ),
  menu: (restaurantId: string, query?: Query) =>
    apiFetch<MenuResponse>(
      API_BASE,
      `/api/restaurants/${encodeURIComponent(restaurantId)}/menu`,
      { query },
    ),
  dishes: (query: Query) =>
    apiFetch<DishSearchResponse>(API_BASE, '/api/dishes', { query }),
};

export const cartApi = {
  get: () => apiFetch<CartView>(API_BASE, '/api/cart'),
  addItem: (body: AddItemRequest) =>
    apiFetch<CartView>(API_BASE, '/api/cart/items', { method: 'POST', body }),
  setQuantity: (dishId: string, quantity: number) =>
    apiFetch<CartView>(API_BASE, `/api/cart/items/${encodeURIComponent(dishId)}`, {
      method: 'PATCH',
      body: { quantity },
    }),
  removeItem: (dishId: string) =>
    apiFetch<CartView>(API_BASE, `/api/cart/items/${encodeURIComponent(dishId)}`, {
      method: 'DELETE',
    }),
  clear: () => apiFetch<CartView>(API_BASE, '/api/cart', { method: 'DELETE' }),
};

// Public plan labels for the usage meter caption: provider, model, key plan
// and the daily free-tier cap, straight from the health endpoint.
export const systemApi = {
  health: () => apiFetch<HealthResponse>(API_BASE, '/api/health'),
  status: () => apiFetch<StatusResponse>(API_BASE, '/api/status'),
};

export const ordersApi = {
  preview: () =>
    apiFetch<ConfirmationView>(API_BASE, '/api/orders/preview', { method: 'POST' }),
  place: (confirmationId: string) =>
    apiFetch<OrderView>(API_BASE, '/api/orders', {
      method: 'POST',
      body: { confirmation_id: confirmationId },
    }),
  list: () => apiFetch<OrderView[]>(API_BASE, '/api/orders'),
  get: (orderId: string) =>
    apiFetch<OrderView>(API_BASE, `/api/orders/${encodeURIComponent(orderId)}`),
  cancel: (orderId: string, reason?: string) =>
    apiFetch<OrderView>(API_BASE, `/api/orders/${encodeURIComponent(orderId)}/cancel`, {
      method: 'POST',
      body: reason ? { reason } : {},
    }),
};
