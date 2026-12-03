import React, { useEffect, useState } from 'react';
import { useApi } from '../../hooks/useApi';

interface UsageRow {
  scope_type: string;
  scope_id: string;
  request_count: number;
  total_tokens: number;
  total_cost: number;
}

const ProjectsUsers: React.FC = () => {
  const { request } = useApi();
  const [usage, setUsage] = useState<UsageRow[]>([]);
  const [tenantId, setTenantId] = useState('default');
  const [issuedKey, setIssuedKey] = useState<string | null>(null);

  const load = async () => {
    const res = await request<{ usage: UsageRow[] }>('/api/v1/auth/usage', 'GET');
    if (res.data && !res.error) setUsage(res.data.usage);
  };

  useEffect(() => {
    load();
  }, []);

  const createKey = async (e: React.FormEvent) => {
    e.preventDefault();
    const res = await request<{ raw_key: string }>('/api/v1/auth/keys', 'POST', {
      tenant_id: tenantId.trim() || 'default',
      role: 'developer',
    });
    if (res.data && !res.error) setIssuedKey(res.data.raw_key);
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold">Projects, Users &amp; API Keys</h1>
        <p className="text-sm text-muted-foreground">Multi-tenant cost attribution and hashed API key management</p>
      </div>

      <form onSubmit={createKey} className="bg-card border border-border rounded-lg p-6 flex flex-wrap gap-3 items-end">
        <div>
          <label className="block text-xs text-muted-foreground mb-1">Tenant ID</label>
          <input value={tenantId} onChange={(e) => setTenantId(e.target.value)} className="p-2 bg-input border border-input rounded-md text-sm" />
        </div>
        <button type="submit" className="px-4 py-2 bg-primary text-primary-foreground rounded-md text-sm">
          Issue API Key
        </button>
        {issuedKey && (
          <div className="text-xs bg-muted px-3 py-2 rounded">
            New Key (copy now): <code>{issuedKey}</code>
          </div>
        )}
      </form>

      <div className="bg-card border border-border rounded-lg overflow-x-auto">
        <table className="w-full text-sm">
          <thead>
            <tr className="bg-muted text-left text-xs uppercase text-muted-foreground">
              <th className="px-4 py-3">Scope Type</th>
              <th className="px-4 py-3">Scope ID</th>
              <th className="px-4 py-3">Requests</th>
              <th className="px-4 py-3">Total Tokens</th>
              <th className="px-4 py-3">Total Cost</th>
            </tr>
          </thead>
          <tbody>
            {usage.length === 0 ? (
              <tr><td colSpan={5} className="px-4 py-6 text-center text-muted-foreground">No usage attribution records yet.</td></tr>
            ) : (
              usage.map((u) => (
                <tr key={`${u.scope_type}:${u.scope_id}`} className="border-t border-border">
                  <td className="px-4 py-3 font-medium">{u.scope_type}</td>
                  <td className="px-4 py-3">{u.scope_id}</td>
                  <td className="px-4 py-3">{u.request_count}</td>
                  <td className="px-4 py-3">{u.total_tokens}</td>
                  <td className="px-4 py-3">${Number(u.total_cost).toFixed(6)}</td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
};

export default ProjectsUsers;
