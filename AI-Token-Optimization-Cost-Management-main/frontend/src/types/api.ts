// API Response Types based on backend schemas

export interface AskResponse {
  success: boolean;
  id: number;
  prompt: string;
  original_prompt: string;
  optimized_prompt: string;
  response: string;
  original_tokens: number;
  optimized_tokens: number;
  tokens_saved: number;
  savings_percentage: number;
  input_tokens: number;
  output_tokens: number;
  total_tokens: number;
  estimated_cost: number;
  cached: boolean;
  created_at: string;
}

export interface ChatRequest {
  conversation_id?: string | null;
  user_message: string;
}

export interface ChatResponse {
  success: boolean;
  conversation_id: string;
  user_message: string;
  assistant_message: string;
  summary_text: string | null;
  original_context_tokens: number;
  compressed_context_tokens: number;
  context_tokens_saved: number;
  compression_percentage: number;
  summary_generated: boolean;
  used_summary: boolean;
  created_at: string;
}

export interface ConversationListItem {
  conversation_id: string;
  summary_text: string | null;
  summary_tokens: number;
  total_context_tokens_saved: number;
  total_summaries_generated: number;
  average_compression_percentage: number;
  created_at: string;
  updated_at: string;
}

export interface ConversationDetailResponse {
  conversation_id: string;
  summary_text: string | null;
  summary_tokens: number;
  total_context_tokens_saved: number;
  total_summaries_generated: number;
  average_compression_percentage: number;
  created_at: string;
  updated_at: string;
  messages: ConversationMessageItem[];
}

export interface ConversationMessageItem {
  id: number;
  user_message: string;
  assistant_message: string;
  original_context_tokens: number;
  compressed_context_tokens: number;
  context_tokens_saved: number;
  compression_percentage: number;
  summary_generated: boolean;
  used_summary: boolean;
  created_at: string;
}

export interface ConversationListResponse {
  items: ConversationListItem[];
  page: number;
  page_size: number;
  total_items: number;
  total_pages: number;
}

export interface HistoryItem {
  id: number;
  prompt: string;
  response: string;
  input_tokens: number;
  output_tokens: number;
  total_tokens: number;
  estimated_cost: number;
  served_from_cache: boolean;
  created_at: string;
}

export interface HistoryResponse {
  items: HistoryItem[];
  page: number;
  page_size: number;
  total_items: number;
  total_pages: number;
}

export interface AnalyticsResponse {
  total_requests: number;
  total_input_tokens: number;
  total_output_tokens: number;
  total_tokens: number;
  total_estimated_cost: number;
  total_cache_hits: number;
  total_cache_misses: number;
  cache_hit_rate: number;
  estimated_requests_saved: number;
  total_tokens_saved: number;
  average_tokens_saved_per_request: number;
  average_savings_percentage: number;
  total_context_tokens_saved: number;
  total_summaries_generated: number;
  average_compression_percentage: number;
}

// --- FinOps & Gateway v1 Types ---

export interface TimeSeriesPoint {
  date: string;
  requests: number;
  tokens: number;
  cost: number;
}

export interface OverviewAnalyticsResponse {
  total_requests: number;
  total_tokens: number;
  total_tokens_saved: number;
  total_spending: number;
  cache_hit_ratio: number;
  avg_latency_ms: number;
  p95_latency_ms: number;
  provider_failure_rate: number;
  time_series: TimeSeriesPoint[];
}

export interface RequestTraceItem {
  request_id: string;
  tenant_id: string;
  user_id: string | null;
  project_id: string | null;
  provider: string;
  model: string;
  status: string;
  input_tokens: number;
  output_tokens: number;
  total_tokens: number;
  tokens_saved: number;
  estimated_cost: number;
  served_from_cache: boolean;
  cache_type: string;
  latency_ms: number;
  retry_count: number;
  fallback_used: boolean;
  quality_degraded: boolean;
  task_category: string | null;
  complexity_score: number | null;
  created_at: string;
}

export interface RequestExplorerResponse {
  items: RequestTraceItem[];
  page: number;
  page_size: number;
  total_items: number;
  total_pages: number;
}

export interface ModelAnalyticsItem {
  provider: string;
  model: string;
  request_count: number;
  total_tokens: number;
  total_cost: number;
  avg_latency_ms: number;
}

export interface ProviderHealthItem {
  provider: string;
  configured: boolean;
  healthy: boolean;
  detail: string;
  latency_ms: number | null;
  circuit_state: string;
  failure_count: number;
}

export interface CacheAnalyticsResponse {
  exact_hits: number;
  exact_misses: number;
  exact_hit_ratio: number;
  semantic_hits: number;
  semantic_misses: number;
  semantic_hit_ratio: number;
  total_cache_hits: number;
  total_requests: number;
  overall_hit_ratio: number;
  average_cache_latency_ms: number;
  exact_entries: number;
  semantic_entries: number;
  invalidations: number;
}

export interface RoutingPolicyItem {
  id: number;
  name: string;
  task_category: string;
  strategy: string;
  preferred_models: string[];
  fallback_models: string[];
  max_cost_per_request: number | null;
  min_quality_tier: string;
  priority: number;
  is_active: boolean;
}

export interface BudgetItem {
  id: number;
  name: string;
  scope_type: string;
  scope_id: string;
  period_type: string;
  limit_amount: number;
  used_amount: number;
  reserved_amount: number;
  warning_threshold_pct: number;
  restriction_threshold_pct: number;
  hard_limit_pct: number;
  enforcement_mode: string;
  is_active: boolean;
  forecast: {
    usage_percentage: number;
    remaining_amount: number;
    daily_burn_rate: number;
    projected_period_spend: number;
    projected_overrun: boolean;
  };
}

export interface GatewayChatResponse {
  success: boolean;
  request_id: string;
  provider: string;
  model: string;
  response: string;
  usage: {
    input_tokens: number;
    output_tokens: number;
    total_tokens: number;
    original_input_tokens: number;
    optimized_input_tokens: number;
    tokens_saved: number;
    savings_percentage: number;
  };
  cost: {
    estimated_cost: number;
    currency: string;
  };
  cache: {
    hit: boolean;
    cache_type: string;
    similarity_score: number | null;
    latency_ms: number;
  };
  optimization: {
    applied: boolean;
    original_prompt: string;
    optimized_prompt: string;
    tokens_saved: number;
    savings_percentage: number;
  };
  routing: {
    provider: string;
    model: string;
    task_category: string;
    complexity_score: number;
    strategy: string;
    estimated_cost: number;
    routing_reason: string;
    policy_name: string;
  };
  budget: {
    checked: boolean;
    warnings: string[];
    model_restricted: boolean;
    utilization_pct: number;
  };
  reliability: {
    retry_count: number;
    fallback_used: boolean;
    fallback_reason: string | null;
    quality_degraded: boolean;
    final_provider: string;
    final_model: string;
  };
  latency_ms: number;
  created_at: string;
}
