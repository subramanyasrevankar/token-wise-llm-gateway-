import React, { useState } from 'react';
import { useApi } from '../../hooks/useApi';
import type { GatewayChatResponse } from '../../types/api';

const GatewayPlayground: React.FC = () => {
  const { request } = useApi();
  const [prompt, setPrompt] = useState('');
  const [providerOverride, setProviderOverride] = useState('');
  const [strategy, setStrategy] = useState<'balanced' | 'cost_optimized' | 'quality_first' | 'latency_first'>('balanced');
  const [tenantId, setTenantId] = useState('default');
  const [optimizePrompt, setOptimizePrompt] = useState(true);
  const [useCache, setUseCache] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [result, setResult] = useState<GatewayChatResponse | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!prompt.trim()) return;
    setSubmitting(true);
    setErrorMsg(null);

    const res = await request<GatewayChatResponse>('/api/v1/gateway/chat', 'POST', {
      prompt: prompt.trim(),
      provider: providerOverride || null,
      routing_strategy: strategy,
      tenant_id: tenantId.trim() || 'default',
      optimize_prompt: optimizePrompt,
      use_cache: useCache,
    });

    if (res.data && !res.error) {
      setResult(res.data);
    } else {
      setErrorMsg(res.error || 'Gateway request failed');
    }
    setSubmitting(false);
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold">LLM Gateway &amp; Prompt Optimizer</h1>
        <p className="text-sm text-muted-foreground">
          Execute requests through the intelligent router, prompt optimizer, cache, and budget engine
        </p>
      </div>

      <form onSubmit={handleSubmit} className="bg-card border border-border rounded-lg p-6 space-y-4">
        <div>
          <label className="block text-sm font-medium mb-1">Prompt</label>
          <textarea
            rows={4}
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
            placeholder="Enter a prompt to route and optimize..."
            className="w-full p-3 bg-input border border-input rounded-md"
          />
        </div>
        <div className="grid grid-cols-1 md:grid-cols-5 gap-4">
          <div>
            <label className="block text-xs text-muted-foreground mb-1">Provider</label>
            <select
              value={providerOverride}
              onChange={(e) => setProviderOverride(e.target.value)}
              className="w-full p-2 bg-input border border-input rounded-md text-sm"
            >
              <option value="">Auto (Router)</option>
              <option value="groq">Groq</option>
              <option value="gemini">Gemini</option>
              <option value="openai">OpenAI</option>
              <option value="anthropic">Anthropic</option>
            </select>
          </div>
          <div>
            <label className="block text-xs text-muted-foreground mb-1">Routing Strategy</label>
            <select
              value={strategy}
              onChange={(e) => setStrategy(e.target.value as typeof strategy)}
              className="w-full p-2 bg-input border border-input rounded-md text-sm"
            >
              <option value="balanced">Balanced</option>
              <option value="cost_optimized">Cost Optimized</option>
              <option value="quality_first">Quality First</option>
              <option value="latency_first">Latency First</option>
            </select>
          </div>
          <div>
            <label className="block text-xs text-muted-foreground mb-1">Tenant ID</label>
            <input
              value={tenantId}
              onChange={(e) => setTenantId(e.target.value)}
              className="w-full p-2 bg-input border border-input rounded-md text-sm"
            />
          </div>
          <label className="flex items-center space-x-2 text-sm pt-5">
            <input type="checkbox" checked={optimizePrompt} onChange={(e) => setOptimizePrompt(e.target.checked)} />
            <span>Optimize Prompt</span>
          </label>
          <label className="flex items-center space-x-2 text-sm pt-5">
            <input type="checkbox" checked={useCache} onChange={(e) => setUseCache(e.target.checked)} />
            <span>Use Exact + Semantic Cache</span>
          </label>
        </div>
        <button
          type="submit"
          disabled={submitting || !prompt.trim()}
          className="px-4 py-2 bg-primary text-primary-foreground rounded-md hover:bg-primary/90 disabled:opacity-50"
        >
          {submitting ? 'Executing...' : 'Send via Gateway'}
        </button>
      </form>

      {errorMsg && <div className="p-4 border border-red-500/40 bg-red-500/10 text-red-500 rounded-md">{errorMsg}</div>}

      {result && (
        <div className="bg-card border border-border rounded-lg p-6 space-y-4">
          <div className="flex flex-wrap justify-between gap-2 text-xs text-muted-foreground">
            <span>Request ID: <code>{result.request_id}</code></span>
            <span>Provider/Model: <strong>{result.provider}:{result.model}</strong></span>
            <span>Cache: <strong>{result.cache.hit ? `HIT (${result.cache.cache_type})` : 'MISS'}</strong></span>
            <span>Cost: <strong>${Number(result.cost.estimated_cost).toFixed(6)}</strong></span>
            <span>Latency: <strong>{result.latency_ms.toFixed(1)} ms</strong></span>
          </div>

          <div className="p-3 bg-muted rounded-md text-sm">
            <strong>Routing Decision:</strong> {result.routing.routing_reason} (task=<code>{result.routing.task_category}</code>, complexity=<code>{result.routing.complexity_score}</code>)
          </div>

          {result.optimization.applied && (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-sm">
              <div className="p-3 border border-border rounded-md">
                <div className="font-semibold mb-1">Original ({result.usage.original_input_tokens} tok)</div>
                <p className="text-muted-foreground">{result.optimization.original_prompt}</p>
              </div>
              <div className="p-3 border border-border rounded-md">
                <div className="font-semibold mb-1">Optimized ({result.usage.optimized_input_tokens} tok, -{result.optimization.savings_percentage}%)</div>
                <p className="text-muted-foreground">{result.optimization.optimized_prompt}</p>
              </div>
            </div>
          )}

          <div>
            <h3 className="font-semibold mb-1">Response</h3>
            <div className="p-4 bg-muted/50 rounded-md whitespace-pre-wrap text-sm">{result.response}</div>
          </div>
        </div>
      )}
    </div>
  );
};

export default GatewayPlayground;
