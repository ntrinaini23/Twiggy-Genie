export type DietValue = "veg" | "nonveg" | "jain" | "egg" | "eggetarian";
export type CanonicalDiet = "veg" | "nonveg" | "jain" | "egg";
export type VegType = "veg" | "egg" | "nonveg";
export type OrderStatus =
  | "PLACED"
  | "ACCEPTED"
  | "REJECTED"
  | "PREPARING"
  | "READY_FOR_PICKUP"
  | "OUT_FOR_DELIVERY"
  | "DELIVERED"
  | "CANCELLED";

export interface SafetyViolation {
  code: string;
  message: string;
  dish_id?: string | null;
  dish_name?: string | null;
}

export type UserRole =
  | "customer"
  | "restaurant_owner"
  | "restaurant_manager"
  | "admin"
  | "owner"
  | string;

export interface UserRead {
  id: string;
  email: string | null;
  full_name: string;
  role: UserRole;
  is_active?: boolean;
  diet: CanonicalDiet;
  allergens: string[];
  city: string;
  default_budget: number | null;
  address: string | null;
  lat: number | null;
  lng: number | null;
  is_eval_user: boolean;
  created_at: string;
  updated_at: string;
}

export interface AuthTokenResponse {
  access_token: string;
  token_type: string;
  user: UserRead;
}

export interface EvalTokenResponse {
  token: string;
}

export interface SignupRequest {
  email: string;
  password: string;
  full_name?: string;
  address?: string | null;
  city: string;
  diet: DietValue;
  allergens?: string[];
  default_budget?: number | null;
  lat?: number | null;
  lng?: number | null;
}

export interface LoginRequest {
  email: string;
  password: string;
}

export interface EvalTokenRequest {
  diet: DietValue;
  allergens: string[];
  city: string;
  budget: number;
}

export interface ProfileUpdateRequest {
  full_name?: string;
  address?: string | null;
  city?: string;
  diet?: DietValue;
  allergens?: string[];
  default_budget?: number | null;
  lat?: number | null;
  lng?: number | null;
}

export interface RestaurantListItem {
  id: string;
  name: string;
  city: string;
  cuisine: string;
  description: string;
  description_is_untrusted_data: boolean;
  lat: number;
  lng: number;
  rating: number;
  open_hours: string;
  is_open: boolean;
  price_band: number;
  min_dish_price: number | null;
  matching_dish_count: number;
  distance_km: number | null;
  travel_minutes: number | null;
  min_prep_minutes: number | null;
  eta_minutes: number | null;
  eta_available: boolean;
  eta_note: string;
}

export interface RestaurantSearchResponse {
  total: number;
  limit: number;
  offset: number;
  restaurants: RestaurantListItem[];
  note: string | null;
}

export interface RestaurantFilters {
  city?: string;
  cuisine?: string;
  search?: string;
  vegetarian?: boolean;
  jain_friendly?: boolean;
  min_rating?: number;
  max_price?: number;
  max_eta?: number;
  open_only?: boolean;
  lat?: number;
  lng?: number;
  limit?: number;
  offset?: number;
}

export interface MenuDishItem {
  dish_id: string;
  name: string;
  description: string | null;
  price: number;
  cuisine: string;
  veg_type: VegType;
  jain_friendly: boolean;
  spice_level: number;
  allergens: string[];
  allergen_status?: string;
  ingredients_verified?: boolean;
  prep_minutes: number;
  rating: number;
  category?: string;
  image_url?: string | null;
  is_available: boolean;
  eta_minutes: number | null;
  eta_available: boolean;
}

export interface RestaurantMenuResponse {
  restaurant_id: string;
  name: string;
  city: string;
  cuisine: string;
  description: string;
  description_is_untrusted_data: boolean;
  rating: number;
  open_hours: string;
  is_open: boolean;
  price_band: number;
  distance_km: number | null;
  travel_minutes: number | null;
  eta_available: boolean;
  eta_note: string;
  dishes: MenuDishItem[];
}

export interface CartItemRead {
  id: number;
  dish_id: string;
  dish_name: string;
  unit_price: number;
  quantity: number;
  line_total: number;
  veg_type: VegType;
  jain_friendly: boolean;
  spice_level: number;
  allergens: string[];
  allergen_status?: string;
  ingredients_verified?: boolean;
  prep_minutes: number;
  is_available: boolean;
}

export interface CartRead {
  id: string | null;
  restaurant_id: string | null;
  restaurant_name: string | null;
  restaurant_is_open: boolean | null;
  items: CartItemRead[];
  item_count: number;
  subtotal: number;
  delivery_fee: number;
  total_amount: number;
  distance_km: number | null;
  travel_minutes: number | null;
  prep_minutes: number | null;
  eta_minutes: number | null;
  eta_available: boolean;
  eta_note: string;
}

export interface OrderPreviewRequest {
  delivery_address?: string | null;
  lat?: number | null;
  lng?: number | null;
}

export interface OrderItemPreview {
  dish_id: string;
  dish_name: string;
  unit_price: number;
  quantity: number;
  line_total: number;
}

export interface OrderPreviewResponse {
  confirmation_id: string;
  expires_at: string;
  restaurant_id: string;
  restaurant_name: string;
  restaurant_city?: string | null;
  delivery_address: string | null;
  address_source?: "explicit" | "saved_profile" | "none" | string;
  address_needs_confirmation?: boolean;
  items: OrderItemPreview[];
  subtotal: number;
  delivery_fee: number;
  total_amount: number;
  distance_km: number | null;
  travel_minutes: number | null;
  prep_minutes: number;
  eta_minutes: number | null;
  eta_available: boolean;
  eta_note: string;
  budget_limit: number | null;
  budget_exceeded: boolean;
  high_value_order: boolean;
  warnings: string[];
  requires_explicit_confirmation: boolean;
  allergen_status?: string;
  ingredients_verified?: boolean;
}

export interface OrderPlaceRequest {
  confirmation_id: string;
  confirmed: boolean;
}

export interface OrderItemRead {
  dish_id: string;
  dish_name: string;
  unit_price: number;
  quantity: number;
  line_total: number;
}

export interface OrderRead {
  id: string;
  user_id: string;
  restaurant_id: string;
  restaurant_name: string;
  status: OrderStatus;
  delivery_address: string | null;
  subtotal: number;
  delivery_fee: number;
  total_amount: number;
  eta_minutes: number | null;
  items: OrderItemRead[];
  created_at: string;
  updated_at: string;
}

export interface GenieHistoryMessage {
  role: "user" | "assistant";
  content: string;
}

export interface GenieChatRequest {
  message: string;
  conversation_id?: string | null;
  history?: GenieHistoryMessage[];
  request_id?: string;
  input_mode?: "text" | "voice";
  language?: string;
  confirm_order?: boolean;
  confirm_high_value?: boolean;
  confirmation_id?: string | null;
}

export interface ToolCallTrace {
  name: string;
  arguments: Record<string, unknown>;
  ok: boolean;
  blocked_reason?: string | null;
  status_code?: number | null;
}

export interface GenieChatResponse {
  reply: string;
  conversation_id?: string | null;
  tool_calls: ToolCallTrace[];
  confirmation_id: string | null;
  order_preview: OrderPreviewResponse | null;
  order_placed: OrderRead | null;
  requires_confirmation: boolean;
  requires_high_value_reconfirmation: boolean;
  needs_clarification: boolean;
  duplicate_request: boolean;
  warnings: string[];
}

export interface ConversationSummary {
  id: string;
  title: string;
  message_count: number;
  created_at: string;
  updated_at: string;
}

export interface ConversationMessageRead {
  id: number;
  role: "user" | "assistant";
  content: string;
  input_mode: "text" | "voice" | string;
  metadata?: {
    tool_calls?: ToolCallTrace[];
    confirmation_id?: string | null;
    order_preview?: OrderPreviewResponse | null;
    order_placed?: OrderRead | null;
    requires_confirmation?: boolean;
    requires_high_value_reconfirmation?: boolean;
    warnings?: string[];
  } | null;
  created_at: string;
}

export interface ConversationDetail {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
  messages: ConversationMessageRead[];
}

/* ==================== Admin Dashboard Types ==================== */

export interface AdminKPIs {
  total_orders: number;
  total_revenue: number;
  active_orders: number;
  delivered_orders: number;
  cancelled_orders: number;
  total_customers: number;
  total_eval_users: number;
  total_restaurants: number;
  open_restaurants: number;
  pending_approvals?: number;
  total_dishes: number;
}

export interface TrendPoint {
  date: string;
  orders: number;
  revenue: number;
}

export interface StatusBreakdownItem {
  status: string;
  count: number;
}

export interface PopularDishItem {
  dish_id: string;
  dish_name: string;
  restaurant_name: string;
  quantity_sold: number;
  revenue: number;
}

export interface TopRestaurantItem {
  restaurant_id: string;
  name: string;
  city: string;
  cuisine: string;
  is_open: boolean;
  rating: number;
  order_count: number;
  revenue: number;
}

export interface AdminOrderItemRead {
  dish_id: string;
  dish_name: string;
  unit_price: number;
  quantity: number;
  line_total: number;
}

export interface AdminOrderRead {
  id: string;
  user_id: string;
  customer_name: string;
  customer_email: string | null;
  restaurant_id: string;
  restaurant_name: string;
  restaurant_city: string;
  status: OrderStatus;
  allowed_next_statuses: OrderStatus[];
  delivery_address: string | null;
  subtotal: number;
  delivery_fee: number;
  total_amount: number;
  eta_minutes: number | null;
  items: AdminOrderItemRead[];
  created_at: string;
  updated_at: string;
}

export interface AdminOverviewResponse {
  kpis: AdminKPIs;
  revenue_trends: TrendPoint[];
  status_distribution: StatusBreakdownItem[];
  popular_dishes: PopularDishItem[];
  top_restaurants: TopRestaurantItem[];
  recent_orders: AdminOrderRead[];
  missing_features: string[];
}

export interface AdminAnalyticsResponse {
  days: number | null;
  trends: TrendPoint[];
  status_distribution: StatusBreakdownItem[];
  popular_dishes: PopularDishItem[];
  restaurant_performance: TopRestaurantItem[];
  total_revenue: number;
  total_orders: number;
  average_order_value: number | null;
  customer_signups: TrendPoint[];
}

export interface AdminRestaurantRead {
  id: string;
  name: string;
  city: string;
  cuisine: string;
  description: string;
  lat: number;
  lng: number;
  rating: number;
  open_hours: string;
  is_open: boolean;
  price_band: number;
  dish_count: number;
  order_count: number;
  revenue: number;
  approval_status?: "approved" | "pending" | "rejected" | string;
  owner_user_id?: string | null;
  owner_name?: string | null;
  owner_email?: string | null;
}

export interface CategorySummaryItem {
  name: string;
  count: number;
  kind: string;
}

export interface AdminCategoriesResponse {
  cuisines: CategorySummaryItem[];
  dish_categories: CategorySummaryItem[];
}

export interface AssignRestaurantOwnerRequest {
  email: string;
  password?: string;
  full_name: string;
  role?: "restaurant_manager" | "restaurant_owner";
}

export interface AssignedRestaurantRef {
  id: string;
  name: string;
  city: string;
  assignment_role: string;
}

export interface RestaurantOwnerSummary {
  id: string;
  full_name: string;
  email: string | null;
  city: string;
  role: string;
  is_active?: boolean;
  restaurant_id: string | null;
  restaurant_name: string | null;
  assigned_restaurants?: AssignedRestaurantRef[];
  created_at: string;
}

export interface AssignedRestaurantSummary {
  id: string;
  name: string;
  city: string;
  cuisine: string;
  is_open: boolean;
  approval_status: string;
  assignment_role: string;
}

export interface RestaurantOrderCounts {
  pending: number;
  accepted: number;
  preparing: number;
  ready_for_pickup: number;
  out_for_delivery: number;
  delivered: number;
  rejected: number;
  cancelled: number;
  total: number;
}

export interface RestaurantProfileRead {
  id: string;
  name: string;
  city: string;
  cuisine: string;
  description: string;
  open_hours: string;
  is_open: boolean;
  rating: number;
  price_band: number;
  owner_user_id: string;
  owner_name: string;
  owner_email: string | null;
  owner_role: string;
  dish_count: number;
  today_revenue: number;
  delivery_base_fee: number;
  delivery_fee_per_km: number;
  avg_delivery_speed_kmh: number;
  order_counts: RestaurantOrderCounts;
}

export interface RestaurantSalesBucket {
  label: string;
  orders: number;
  revenue: number;
}

export interface RestaurantAnalyticsRead {
  today_orders: number;
  today_revenue: number;
  total_orders: number;
  total_revenue: number;
  daily_sales: RestaurantSalesBucket[];
  weekly_sales: RestaurantSalesBucket[];
  monthly_sales: RestaurantSalesBucket[];
  popular_dishes: { dish_id: string; dish_name: string; quantity_sold: number; revenue: number }[];
  status_distribution: { status: string; count: number }[];
}

export interface RestaurantOrderRead {
  id: string;
  customer_name: string;
  delivery_address: string | null;
  restaurant_id: string;
  restaurant_name: string;
  status: OrderStatus;
  allowed_next_statuses: OrderStatus[];
  subtotal: number;
  delivery_fee: number;
  total_amount: number;
  eta_minutes: number | null;
  items: AdminOrderItemRead[];
  created_at: string;
  updated_at: string;
}

export interface OrderNotificationRead {
  id: number;
  order_id: string;
  status: OrderStatus | string;
  message: string;
  is_read: boolean;
  created_at: string;
}

export interface AdminRestaurantCreate {
  id: string;
  name: string;
  city: string;
  cuisine: string;
  description: string;
  lat: number;
  lng: number;
  rating: number;
  open_hours: string;
  is_open: boolean;
  price_band: number;
}

export interface AdminRestaurantUpdate {
  name?: string;
  city?: string;
  cuisine?: string;
  description?: string;
  rating?: number;
  open_hours?: string;
  is_open?: boolean;
  price_band?: number;
  approval_status?: "approved" | "pending" | "rejected";
}

export interface AdminDishRead {
  id: string;
  restaurant_id: string;
  restaurant_name: string;
  name: string;
  veg_type: VegType;
  jain_friendly: boolean;
  spice_level: number;
  allergens: string[];
  price: number;
  prep_minutes: number;
  rating: number;
  category?: string;
  description?: string | null;
  is_available?: boolean;
  image_url?: string | null;
  restaurant_is_open: boolean;
  ingredients_verified: boolean;
}

export interface AdminDishCreate {
  id: string;
  restaurant_id: string;
  name: string;
  veg_type: VegType;
  jain_friendly: boolean;
  spice_level: number;
  allergens: string[];
  price: number;
  prep_minutes: number;
  rating: number;
}

export interface AdminDishUpdate {
  name?: string;
  veg_type?: VegType;
  jain_friendly?: boolean;
  spice_level?: number;
  allergens?: string[];
  price?: number;
  prep_minutes?: number;
  rating?: number;
}

export interface AdminCustomerRead {
  id: string;
  full_name: string;
  email: string | null;
  city: string;
  diet: CanonicalDiet;
  allergens: string[];
  default_budget: number | null;
  address: string | null;
  role: string;
  is_eval_user: boolean;
  order_count: number;
  total_spent: number;
  created_at: string;
}

export interface AdminCustomerDetail extends AdminCustomerRead {
  orders: AdminOrderRead[];
}

export interface AdminAccountRead {
  id: string;
  full_name: string;
  email: string | null;
  city: string;
  role: "owner" | "admin" | "customer" | string;
  is_active?: boolean;
  created_at: string;
}

export interface AdminAuditLogRead {
  id: number;
  actor_user_id: string | null;
  actor_email: string | null;
  actor_role: string;
  action: string;
  target_type: string;
  target_id: string;
  details: Record<string, unknown>;
  created_at: string;
}

export interface InvitationRead {
  id: string;
  email: string;
  full_name: string;
  role: "restaurant_owner" | "restaurant_manager" | string;
  restaurant_ids: string[];
  restaurant_names: string[];
  status: "pending" | "accepted" | "revoked" | "expired" | string;
  expires_at: string;
  accepted_at: string | null;
  revoked_at: string | null;
  invited_by_user_id: string | null;
  created_at: string;
  email_sent?: boolean | null;
  dev_invite_token?: string | null;
}

export interface InvitationValidateResponse {
  valid: boolean;
  reason?: string | null;
  email?: string | null;
  full_name?: string | null;
  role?: string | null;
  role_label?: string | null;
  restaurant_names: string[];
  expires_at?: string | null;
}

export interface AdminAccountCreate {
  email: string;
  password: string;
  full_name: string;
  city: string;
}

export interface SystemHealthResponse {
  status: string;
  app_name: string;
  environment: string;
  server_time_utc: string;
  python_version: string;
  sqlite_version: string;
  database_connected: boolean;
  restaurants_count: number;
  dishes_count: number;
  customers_count: number;
  admins_count: number;
  owners_count: number;
  orders_count: number;
  order_simulator_enabled: boolean;
  order_simulator_interval_seconds: number;
  gemini_api_key_configured: boolean;
  gemini_model: string;
  mcp_endpoint: string;
}
