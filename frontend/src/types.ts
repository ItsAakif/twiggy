// Shared vocabulary with the backend. REST field names mirror the Pydantic models
// in backend/app/commerce/schemas.py and backend/app/core/auth.py one to one, so
// the frontend and the API never drift into two names for one concept.
// SSE event payloads mirror the frozen contract in architecture-plan.md section 3.3.

export type Diet = 'veg' | 'jain' | 'eggetarian' | 'nonveg';
export type VegType = 'veg' | 'egg' | 'nonveg';
export type Allergen =
  | 'dairy'
  | 'egg'
  | 'gluten'
  | 'peanut'
  | 'shellfish'
  | 'soy'
  | 'tree_nut';
export type OrderStatus =
  | 'PLACED'
  | 'ACCEPTED'
  | 'PREPARING'
  | 'OUT_FOR_DELIVERY'
  | 'DELIVERED'
  | 'CANCELLED';
export type SortOrder =
  | 'relevance'
  | 'rating'
  | 'rating_desc'
  | 'eta'
  | 'eta_asc'
  | 'price'
  | 'price_asc';

export const ALLERGENS: Allergen[] = [
  'dairy',
  'egg',
  'gluten',
  'peanut',
  'shellfish',
  'soy',
  'tree_nut',
];

export const DIETS: Diet[] = ['veg', 'jain', 'eggetarian', 'nonveg'];

// Auth (backend/app/core/auth.py)

export interface TokenResponse {
  token: string;
}

export interface ProfileResponse {
  email: string | null;
  source: string;
  display_name: string | null;
  phone: string | null;
  diet: string;
  allergens: string[];
  default_budget_inr: number | null;
  address_line: string | null;
  city: string;
  lat: number;
  lng: number;
  city_resolution: string;
}

export interface SignupRequest {
  email: string;
  password: string;
  display_name?: string | null;
  diet?: string;
  allergens?: string[];
  city?: string | null;
  default_budget_inr?: number | null;
  address_line?: string | null;
  lat?: number | null;
  lng?: number | null;
}

export interface LoginRequest {
  email: string;
  password: string;
}

export interface ProfileUpdateRequest {
  display_name?: string | null;
  phone?: string | null;
  diet?: string | null;
  allergens?: string[] | null;
  default_budget_inr?: number | null;
  address_line?: string | null;
  city?: string | null;
  lat?: number | null;
  lng?: number | null;
}

// Catalog (backend/app/commerce/schemas.py)

export interface CityView {
  name: string;
  lat: number;
  lng: number;
  avg_speed_kmh: number;
}

export interface CitiesResponse {
  cities: CityView[];
}

export interface AppliedFilters {
  city: string;
  city_resolution: string;
  cuisine: string | null;
  diet: string | null;
  veg: boolean;
  max_price_inr: number | null;
  min_rating: number | null;
  eta_max_minutes: number | null;
  q: string | null;
  restaurant_id: string | null;
  open_only: boolean;
  sort: string;
  limit: number;
  offset: number;
  user_lat: number;
  user_lng: number;
  avg_speed_kmh: number;
  handling_buffer_minutes: number;
  excluded_allergens: string[];
  allowed_veg_types: string[];
  require_jain_friendly: boolean;
  eta_rule: string;
}

export interface RestaurantHit {
  restaurant_id: string;
  name: string;
  city: string;
  cuisine: string;
  rating: number;
  price_band: number;
  is_open: boolean;
  orderable: boolean;
  open_hours: string;
  description: string;
  description_is_untrusted: boolean;
  eta_minutes: number;
  distance_km: number;
  min_price_inr: number | null;
  max_price_inr: number | null;
  dishes_matched: number;
}

export interface DishHit {
  dish_id: string;
  restaurant_id: string;
  restaurant_name: string;
  name: string;
  veg_type: VegType;
  jain_friendly: boolean;
  spice_level: number;
  allergens: string[];
  price_inr: number;
  prep_minutes: number;
  rating: number;
  eta_minutes: number;
  distance_km: number;
  is_open: boolean;
  orderable: boolean;
}

export interface RestaurantSearchResponse {
  restaurants: RestaurantHit[];
  applied_filters: AppliedFilters;
  total: number;
}

export interface DishSearchResponse {
  dishes: DishHit[];
  applied_filters: AppliedFilters;
  total: number;
}

export interface CartWarning {
  code?: string;
  message?: string;
  restaurant_id?: string | null;
  restaurant_name?: string | null;
  [key: string]: unknown;
}

export interface MenuResponse {
  restaurant: RestaurantHit;
  dishes: DishHit[];
  orderable: boolean;
  applied_filters: AppliedFilters;
  warnings: CartWarning[];
}

// Cart

export interface CartLineView {
  dish_id: string;
  name: string;
  veg_type: VegType;
  jain_friendly: boolean;
  allergens: string[];
  quantity: number;
  unit_price_inr: number;
  line_total_inr: number;
}

export interface CartView {
  cart_id: string;
  restaurant_id: string | null;
  restaurant_name: string | null;
  is_open: boolean | null;
  items: CartLineView[];
  item_count: number;
  subtotal_inr: number;
  delivery_fee_inr: number;
  total_inr: number;
  currency: string;
  is_empty: boolean;
  version: number;
  updated_at: string;
  warnings: CartWarning[];
}

export interface AddItemRequest {
  dish_id: string;
  quantity?: number;
  set_quantity?: number | null;
  replace_cart?: boolean;
}

// Orders

export interface ConfirmationView {
  confirmation_id: string;
  cart_hash: string;
  restaurant_id: string | null;
  restaurant_name: string | null;
  items: CartLineView[];
  item_count: number;
  subtotal_inr: number;
  delivery_fee_inr: number;
  total_inr: number;
  currency: string;
  over_2000: boolean;
  over_budget_disclosed: boolean;
  budget_threshold_inr: number;
  expires_at: string;
  warnings: CartWarning[];
}

export interface OrderItemView {
  dish_id: string;
  name: string;
  veg_type: VegType;
  jain_friendly: boolean;
  allergens: string[];
  quantity: number;
  unit_price_inr: number;
  line_total_inr: number;
}

export interface OrderScheduleView {
  placed_at: string;
  accepted_at: string;
  preparing_at: string;
  out_for_delivery_at: string;
  delivered_at: string;
}

export interface OrderView {
  order_id: string;
  confirmation_id: string;
  restaurant_id: string;
  restaurant_name: string | null;
  status: string;
  items: OrderItemView[];
  item_count: number;
  subtotal_inr: number;
  delivery_fee_inr: number;
  total_inr: number;
  currency: string;
  eta_minutes: number;
  eta_minutes_remaining: number;
  promised_by: string;
  travel_km: number;
  delivery_address: string;
  delivery_lat: number;
  delivery_lng: number;
  schedule: OrderScheduleView;
  placed_at: string;
  cancelled_at: string | null;
  cancellable: boolean;
  is_terminal: boolean;
  warnings: CartWarning[];
}

// Error envelope (backend/app/core/errors.py). Every non-2xx answers this shape.

export interface ErrorEnvelope {
  error: {
    code: string;
    message: string;
    details: Record<string, unknown>;
  };
}

// Chat SSE events (frozen contract, architecture-plan.md section 3.3, with the
// orchestrator's canonical money vocabulary: every money field is *_inr everywhere,
// REST, MCP structuredContent and SSE alike).

export interface RunStartEvent {
  run_id: string;
  turn_id: string;
  session_id: string;
  resumed: boolean;
  ts: string;
}

export interface MessageDeltaEvent {
  message_id: string;
  seq: number;
  delta: string;
}

export interface DishCard {
  dish_id: string;
  name: string;
  restaurant_name: string;
  price_inr: number;
  veg_type: VegType;
  spice_level: number;
}

export interface MessageEndEvent {
  message_id: string;
  content: string;
  finish_reason: string;
  /** Additive: suggestion cards captured from the turn's catalogue searches. */
  dishes?: DishCard[];
}

export interface ToolStartEvent {
  tool_call_id: string;
  name: string;
  args: unknown;
  started_at: string;
}

export interface ToolEndEvent {
  tool_call_id: string;
  name: string;
  status: 'ok' | 'rejected' | 'error';
  duration_ms: number;
  summary: string;
  error_code?: string;
  result_brief?: string;
}

export interface CartUpdatedEvent {
  cart: CartView;
  cause: string;
}

export interface ClarifyOption {
  id: string;
  label: string;
  value: string;
}

export interface ClarifyEvent {
  question_id: string;
  question: string;
  options: ClarifyOption[];
  allow_free_text: boolean;
}

export interface ConfirmRequestEvent {
  confirmation_id: string;
  items: CartLineView[];
  item_count: number;
  subtotal_inr: number;
  delivery_fee_inr: number;
  total_inr: number;
  currency: string;
  eta_minutes: number;
  over_2000: boolean;
  requires_ack: boolean;
  expires_at: string;
  restaurant_id: string | null;
  restaurant_name: string | null;
  warnings: CartWarning[];
}

export interface OrderPlacedEvent {
  order_id: string;
  status: 'PLACED';
  total_inr: number;
  currency: string;
  eta_minutes: number;
  estimated_delivery_at: string;
  restaurant_name: string;
  tracking_url: string | null;
}

export interface OrderStatusEvent {
  order_id: string;
  status: string;
  at: string;
  eta_minutes_remaining: number;
  is_terminal: boolean;
  // previous_status appears in the architecture plan table but not in the frozen
  // event brief, so it is omitted here until the agent contract confirms it.
}

export interface UsageEvent {
  input_tokens: number;
  output_tokens: number;
  cost_usd: number;
}

export interface StreamErrorEvent {
  code: string;
  message: string;
  retryable: boolean;
}

export type FinishReason =
  | 'answered'
  | 'clarify'
  | 'refused'
  | 'awaiting_confirmation'
  | 'order_placed'
  | 'max_turns'
  | 'error';

export interface RunEndUsage {
  input_tokens: number;
  output_tokens: number;
  total_tokens: number;
  cost_usd: number;
  model: string;
  provider: string;
}

export interface RunEndEvent {
  run_id: string;
  turn_id: string;
  finish_reason: FinishReason;
  message_id?: string | null;
  usage: RunEndUsage;
  tool_call_count: number;
  latency_ms: number;
}

export type ChatStreamEvent =
  | { event: 'run.start'; data: RunStartEvent }
  | { event: 'message.delta'; data: MessageDeltaEvent }
  | { event: 'message.end'; data: MessageEndEvent }
  | { event: 'tool.start'; data: ToolStartEvent }
  | { event: 'tool.end'; data: ToolEndEvent }
  | { event: 'cart.updated'; data: CartUpdatedEvent }
  | { event: 'clarify'; data: ClarifyEvent }
  | { event: 'confirm.request'; data: ConfirmRequestEvent }
  | { event: 'order.placed'; data: OrderPlacedEvent }
  | { event: 'order.status'; data: OrderStatusEvent }
  | { event: 'usage'; data: UsageEvent }
  | { event: 'error'; data: StreamErrorEvent }
  | { event: 'run.end'; data: RunEndEvent };

// Public liveness and plan labels from GET /api/health. The llm_* fields are
// additive judge guidance from settings (provider, model, key plan and the
// daily free-tier request cap), present on both the ok and degraded answers.
export interface HealthResponse {
  status: string;
  db: string;
  version: string;
  llm_provider: string;
  llm_model: string;
  llm_key_plan: string;
  llm_daily_free_cap: number;
  /** This deployment's own tally of provider requests since UTC midnight;
   *  null on the degraded answer when the database is unreachable. */
  llm_calls_today: number | null;
}

// One-click practice accounts: the profile POSTed to /api/eval/token, the
// contract endpoint that creates a fresh user and returns its bearer token.
export interface EvalTokenRequest {
  diet: string;
  allergens: string[];
  city: string;
  budget: number;
}

// Public deployment facts from GET /api/status. Every number comes from the
// live database, the tool registry or the runner-written eval report.
export interface StatusResponse {
  status: string;
  version: string;
  server_started_at: string;
  database: { engine: string; status: string };
  llm: {
    provider: string;
    model: string;
    key_plan: string;
    daily_free_cap: number;
    calls_today: number | null;
  };
  catalogue?: { restaurants: number; dishes: number; cities: string[] };
  mcp?: { path: string; tools: string[] };
  evals?: {
    source: string;
    git_revision?: string;
    finished_utc?: string;
    intents_completed?: number;
    intents_passed?: number;
    task_success_rate?: number;
    constraint_violations?: number;
    latency_p50_ms?: number;
    latency_p95_ms?: number;
    avg_tool_calls?: number;
  };
}
