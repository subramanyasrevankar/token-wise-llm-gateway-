import React, { useEffect, useState } from 'react';
import { useApi } from '../../hooks/useApi';
import type { CacheAnalyticsResponse, ProviderHealthItem } from '../../types/api';

const Infrastructure: React.FC = () => {
  const { request } = useApi();
  const [cacheStats, setCacheStats] = useState<CacheAnalyticsResponse | null>(null);
  const [providers, setProviders] = useState<ProviderHealthItem[]>([]);

  const load = async () => {
    const cRes = await request<CacheAnalyticsResponse>('/api/v1/analytics/cache', 'GET');
    if (cRes.data && !cRes.error) setCacheStats(cRes.data);

    const pRes = await request<{ providers: ProviderHealthItem[] }>('/api/v1/providers/health', 'GET');
    if (pRes.data && !pRes.error) setProviders(pRes.data.providers);
  };

  useEffect(() => {
    load();
  }, []);

  const invalidateAll = async () => {
    await request('/api/v1/cache/invalidate', 'POST', {});
    load();
  };

  return (
    <div className="space-y-6">
      <div className="flex justify-between items-center">
        <div>
          <h1 className="text-2xl font-bold">Cache &amp; Provider Health</h1>
          <p className="text-sm text-muted-foreground">Exact/semantic cache hit ratios, circuit breakers, and provider status</p>
        </div>
        <button onClick={invalidateAll} className="px-4 py-2 bg-muted rounded-md text-sm hover:bg-muted/80">
          Invalidate Cache
        </button>
      </div>

      {cacheStats && (
        <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
          <div className="bg-card border border-border rounded-lg p-4">
            <div className="text-xs text-muted-foreground">Exact Hit Ratio</div>
            <div className="text-xl font-bold">{(cacheStats.exact_hit_ratio * 100).toFixed(1)}%</div>
            <div className="text-xs text-muted-foreground">{cacheStats.exact_hits} hits / {cacheStats.exact_entries} entries</div>
          </div>
          <div className="bg-card border border-border rounded-lg p-4">
            <div className="text-xs text-muted-foreground">Semantic Hit Ratio</div>
            <div className="text-xl font-bold">{(cacheStats.semantic_hit_ratio * 100).toFixed(1)}%</div>
            <div className="text-xs text-muted-foreground">{cacheStats.semantic_hits} hits / {cacheStats.semantic_entries} entries</div>
          </div>
          <div className="bg-card border border-border rounded-lg p-4">
            <div className="text-xs text-muted-foreground">Avg Cache Latency</div>
            <div className="text-xl font-bold">{cacheStats.average_cache_latency_ms.toFixed(2)} ms</div>
          </div>
          <div className="bg-card border border-border rounded-lg p-4">
            <div className="text-xs text-muted-foreground">Invalidations</div>
            <div className="text-xl font-bold">{cacheStats.invalidations}</div>
          </div>
        </div>
      )}

      <div className="bg-card border border-border rounded-lg overflow-x-auto">
        <table className="w-full text-sm">
          <thead>
            <tr className="bg-muted text-left text-xs uppercase text-muted-foreground">
              <th className="px-4 py-3">Provider</th>
              <th className="px-4 py-3">Configured</th>
              <th className="px-4 py-3">Healthy</th>
              <th className="px-4 py-3">Circuit Breaker</th>
              <th className="px-4 py-3">Failures</th>
              <th className="px-4 py-3">Detail</th>
            </tr>
          </thead>
          <tbody>
            {providers.map((p) => (
              <tr key={p.provider} className="border-t border-border">
                <td className="px-4 py-3 font-medium">{p.provider}</td>
                <td className="px-4 py-3">{p.configured ? 'Yes' : 'No'}</td>
                <td className="px-4 py-3">{p.healthy ? 'Healthy' : 'Degraded'}</td>
                <td className="px-4 py-3">{p.circuit_state}</td>
                <td className="px-4 py-3">{p.failure_count}</td>
                <td className="px-4 py-3 text-muted-foreground">{p.detail}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
};

export default Infrastructure;
