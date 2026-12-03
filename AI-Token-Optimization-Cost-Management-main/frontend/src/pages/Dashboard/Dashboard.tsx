import React, { useEffect, useState } from 'react';
import { useApi } from '../../hooks/useApi';
import type {
  ModelAnalyticsItem,
  OverviewAnalyticsResponse,
} from '../../types/api';
import KPIcard from '../../components/dashboard/KPIcard';
import StatsGrid from '../../components/dashboard/StatsGrid';
import LineChart from '../../components/charts/LineChart';
import { formatCurrency, formatNumber } from '../../utils/formatters';

const Dashboard: React.FC = () => {
  const { request, loading, error } = useApi();
  const [overview, setOverview] = useState<OverviewAnalyticsResponse | null>(null);
  const [models, setModels] = useState<ModelAnalyticsItem[]>([]);

  useEffect(() => {
    const fetchData = async () => {
      const ovRes = await request<OverviewAnalyticsResponse>('/api/v1/analytics/overview', 'GET');
      if (ovRes.data && !ovRes.error) {
        setOverview(ovRes.data);
      }
      const modRes = await request<{ models: ModelAnalyticsItem[] }>('/api/v1/analytics/models', 'GET');
      if (modRes.data && !modRes.error) {
        setModels(modRes.data.models);
      }
    };

    fetchData();
  }, [request]);

  if (loading && !overview) {
    return <div className="flex min-h-[200px] items-center justify-center">Loading...</div>;
  }

  if (error && !overview) {
    return <div className="flex min-h-[200px] items-center justify-center text-red-500">Error: {error}</div>;
  }

  const chartData = (overview?.time_series || []).map((pt) => ({
    name: pt.date,
    tokens: pt.tokens,
    cost: Number(pt.cost),
    requests: pt.requests,
  }));

  return (
    <div className="space-y-6">
      <div className="flex justify-between items-start">
        <div>
          <h1 className="text-2xl font-bold">AI FinOps &amp; LLM Gateway Overview</h1>
          <p className="text-sm text-muted-foreground">
            Live gateway spending, token optimization, cache efficiency, and latency telemetry
          </p>
        </div>
        <div className="text-sm text-muted-foreground">
          Last updated: {new Date().toLocaleTimeString()}
        </div>
      </div>

      {overview && (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
          <KPIcard
            title="Total Spending"
            value={formatCurrency(Number(overview.total_spending))}
            icon={<span>$</span>}
            color="yellow"
          />
          <KPIcard
            title="Total Requests"
            value={formatNumber(overview.total_requests)}
            icon={<span>#</span>}
            color="blue"
          />
          <KPIcard
            title="Total Tokens"
            value={formatNumber(overview.total_tokens)}
            icon={<span>T</span>}
            color="green"
          />
          <KPIcard
            title="Cache Hit Ratio"
            value={`${(overview.cache_hit_ratio * 100).toFixed(1)}%`}
            icon={<span>C</span>}
            color="purple"
          />
        </div>
      )}

      {overview && (
        <div className="bg-card text-card-foreground shadow-sm rounded-lg border border-border p-6">
          <h3 className="text-lg font-semibold mb-4">Latency &amp; Reliability Telemetry</h3>
          <StatsGrid
            stats={[
              { label: 'Average Latency', value: `${overview.avg_latency_ms.toFixed(1)} ms` },
              { label: 'P95 Latency', value: `${overview.p95_latency_ms.toFixed(1)} ms` },
              { label: 'Tokens Saved (Opt)', value: formatNumber(overview.total_tokens_saved) },
              { label: 'Provider Failure Rate', value: `${(overview.provider_failure_rate * 100).toFixed(2)}%` },
            ]}
            columns={4}
          />
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="bg-card text-card-foreground shadow-sm rounded-lg border border-border p-6">
          <h3 className="text-lg font-semibold mb-4">Token Usage Over Time</h3>
          {chartData.length > 0 ? (
            <LineChart data={chartData} dataKey="tokens" strokeColor="#3b82f6" />
          ) : (
            <p className="text-sm text-muted-foreground">No gateway requests recorded yet.</p>
          )}
        </div>
        <div className="bg-card text-card-foreground shadow-sm rounded-lg border border-border p-6">
          <h3 className="text-lg font-semibold mb-4">Cost Over Time (USD)</h3>
          {chartData.length > 0 ? (
            <LineChart data={chartData} dataKey="cost" strokeColor="#f59e0b" />
          ) : (
            <p className="text-sm text-muted-foreground">No gateway cost data recorded yet.</p>
          )}
        </div>
      </div>

      <div className="bg-card text-card-foreground shadow-sm rounded-lg border border-border p-6">
        <h3 className="text-lg font-semibold mb-4">Model Cost &amp; Latency Comparison</h3>
        {models.length === 0 ? (
          <p className="text-sm text-muted-foreground">No model analytics available yet.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b text-left text-muted-foreground">
                  <th className="py-2 pr-4">Provider</th>
                  <th className="py-2 pr-4">Model</th>
                  <th className="py-2 pr-4">Requests</th>
                  <th className="py-2 pr-4">Total Tokens</th>
                  <th className="py-2 pr-4">Total Cost</th>
                  <th className="py-2">Avg Latency</th>
                </tr>
              </thead>
              <tbody>
                {models.map((m) => (
                  <tr key={`${m.provider}:${m.model}`} className="border-b last:border-0">
                    <td className="py-2 pr-4 font-medium">{m.provider}</td>
                    <td className="py-2 pr-4">{m.model}</td>
                    <td className="py-2 pr-4">{formatNumber(m.request_count)}</td>
                    <td className="py-2 pr-4">{formatNumber(m.total_tokens)}</td>
                    <td className="py-2 pr-4">{formatCurrency(Number(m.total_cost))}</td>
                    <td className="py-2">{m.avg_latency_ms.toFixed(1)} ms</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
};

export default Dashboard;
