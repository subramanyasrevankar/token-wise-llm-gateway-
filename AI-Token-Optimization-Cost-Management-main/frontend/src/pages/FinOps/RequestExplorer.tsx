import React, { useEffect, useState } from 'react';
import { useApi } from '../../hooks/useApi';
import type { RequestExplorerResponse, RequestTraceItem } from '../../types/api';

const RequestExplorer: React.FC = () => {
  const { request, loading } = useApi();
  const [items, setItems] = useState<RequestTraceItem[]>([]);
  const [providerFilter, setProviderFilter] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [page, setPage] = useState(1);
  const [totalPages, setTotalPages] = useState(0);

  const load = async () => {
    const params: Record<string, string | number> = { page, page_size: 20 };
    if (providerFilter) params.provider = providerFilter;
    if (statusFilter) params.status = statusFilter;

    const res = await request<RequestExplorerResponse>('/api/v1/analytics/requests', 'GET', undefined, params);
    if (res.data && !res.error) {
      setItems(res.data.items);
      setTotalPages(res.data.total_pages);
    }
  };

  useEffect(() => {
    load();
  }, [page, providerFilter, statusFilter]);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap justify-between items-center gap-4">
        <div>
          <h1 className="text-2xl font-bold">Request Explorer</h1>
          <p className="text-sm text-muted-foreground">Inspect per-request traces, routing, caching, cost, and retries</p>
        </div>
        <div className="flex space-x-3">
          <select
            value={providerFilter}
            onChange={(e) => { setProviderFilter(e.target.value); setPage(1); }}
            className="px-3 py-2 bg-input border border-input rounded-md text-sm"
          >
            <option value="">All Providers</option>
            <option value="gemini">Gemini</option>
            <option value="groq">Groq</option>
            <option value="openai">OpenAI</option>
            <option value="anthropic">Anthropic</option>
          </select>
          <select
            value={statusFilter}
            onChange={(e) => { setStatusFilter(e.target.value); setPage(1); }}
            className="px-3 py-2 bg-input border border-input rounded-md text-sm"
          >
            <option value="">All Statuses</option>
            <option value="success">Success</option>
            <option value="error">Error</option>
          </select>
        </div>
      </div>

      <div className="bg-card border border-border rounded-lg overflow-x-auto">
        <table className="w-full text-sm">
          <thead>
            <tr className="bg-muted text-left text-xs uppercase text-muted-foreground">
              <th className="px-4 py-3">Request ID</th>
              <th className="px-4 py-3">Tenant</th>
              <th className="px-4 py-3">Provider / Model</th>
              <th className="px-4 py-3">Tokens</th>
              <th className="px-4 py-3">Cost</th>
              <th className="px-4 py-3">Latency</th>
              <th className="px-4 py-3">Cache</th>
              <th className="px-4 py-3">Retries</th>
              <th className="px-4 py-3">Status</th>
            </tr>
          </thead>
          <tbody>
            {loading && items.length === 0 ? (
              <tr><td colSpan={9} className="px-4 py-6 text-center text-muted-foreground">Loading...</td></tr>
            ) : items.length === 0 ? (
              <tr><td colSpan={9} className="px-4 py-6 text-center text-muted-foreground">No request traces found.</td></tr>
            ) : (
              items.map((r) => (
                <tr key={r.request_id} className="border-t border-border">
                  <td className="px-4 py-3 font-mono text-xs">{r.request_id.slice(0, 8)}...</td>
                  <td className="px-4 py-3">{r.tenant_id}</td>
                  <td className="px-4 py-3">{r.provider}:{r.model}</td>
                  <td className="px-4 py-3">{r.total_tokens}</td>
                  <td className="px-4 py-3">${Number(r.estimated_cost).toFixed(6)}</td>
                  <td className="px-4 py-3">{r.latency_ms.toFixed(1)} ms</td>
                  <td className="px-4 py-3">{r.served_from_cache ? r.cache_type : 'miss'}</td>
                  <td className="px-4 py-3">{r.retry_count}</td>
                  <td className="px-4 py-3">{r.status}</td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>

      <div className="flex justify-center space-x-2">
        <button
          onClick={() => setPage((p) => Math.max(1, p - 1))}
          disabled={page <= 1}
          className="px-3 py-1 bg-muted rounded-md disabled:opacity-50"
        >
          Previous
        </button>
        <span className="px-3 py-1 text-sm text-muted-foreground">
          Page {page} of {Math.max(1, totalPages)}
        </span>
        <button
          onClick={() => setPage((p) => p + 1)}
          disabled={page >= totalPages}
          className="px-3 py-1 bg-muted rounded-md disabled:opacity-50"
        >
          Next
        </button>
      </div>
    </div>
  );
};

export default RequestExplorer;
