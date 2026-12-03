import React, { useEffect, useState } from 'react';
import { useApi } from '../../hooks/useApi';
import type { BudgetItem } from '../../types/api';

const Budgets: React.FC = () => {
  const { request } = useApi();
  const [budgets, setBudgets] = useState<BudgetItem[]>([]);
  const [name, setName] = useState('');
  const [scopeId, setScopeId] = useState('default');
  const [limitAmount, setLimitAmount] = useState('10.00');

  const load = async () => {
    const res = await request<{ budgets: BudgetItem[] }>('/api/v1/budgets', 'GET');
    if (res.data && !res.error) setBudgets(res.data.budgets);
  };

  useEffect(() => {
    load();
  }, []);

  const createBudget = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim()) return;
    const res = await request('/api/v1/budgets', 'POST', {
      name: name.trim(),
      scope_type: 'tenant',
      scope_id: scopeId.trim() || 'default',
      period_type: 'monthly',
      limit_amount: limitAmount,
    });
    if (!res.error) {
      setName('');
      load();
    }
  };

  const resetBudget = async (id: number) => {
    await request(`/api/v1/budgets/${id}/reset`, 'POST', {});
    load();
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold">FinOps Budget Management</h1>
        <p className="text-sm text-muted-foreground">Track spending limits, threshold enforcement, and end-of-period forecasts</p>
      </div>

      <form onSubmit={createBudget} className="bg-card border border-border rounded-lg p-6 grid grid-cols-1 md:grid-cols-4 gap-3 items-end">
        <div>
          <label className="block text-xs text-muted-foreground mb-1">Budget Name</label>
          <input value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. prod-monthly" className="w-full p-2 bg-input border border-input rounded-md text-sm" />
        </div>
        <div>
          <label className="block text-xs text-muted-foreground mb-1">Tenant ID</label>
          <input value={scopeId} onChange={(e) => setScopeId(e.target.value)} className="w-full p-2 bg-input border border-input rounded-md text-sm" />
        </div>
        <div>
          <label className="block text-xs text-muted-foreground mb-1">Limit (USD)</label>
          <input value={limitAmount} onChange={(e) => setLimitAmount(e.target.value)} className="w-full p-2 bg-input border border-input rounded-md text-sm" />
        </div>
        <button type="submit" className="px-4 py-2 bg-primary text-primary-foreground rounded-md text-sm">Create Budget</button>
      </form>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {budgets.length === 0 ? (
          <div className="text-sm text-muted-foreground">No budgets configured yet.</div>
        ) : (
          budgets.map((b) => (
            <div key={b.id} className="bg-card border border-border rounded-lg p-5 space-y-2">
              <div className="flex justify-between items-center">
                <h3 className="font-semibold">{b.name}</h3>
                <span className="text-xs px-2 py-0.5 rounded bg-muted">{b.scope_type}:{b.scope_id}</span>
              </div>
              <div className="text-sm text-muted-foreground">
                Used: <strong>${Number(b.used_amount).toFixed(4)}</strong> / ${Number(b.limit_amount).toFixed(2)} ({b.forecast.usage_percentage.toFixed(1)}%)
              </div>
              <div className="text-xs text-muted-foreground">
                Projected Spend: ${Number(b.forecast.projected_period_spend).toFixed(4)} ({b.forecast.projected_overrun ? 'Overrun Risk' : 'On Track'})
              </div>
              <button onClick={() => resetBudget(b.id)} className="text-xs px-3 py-1 bg-muted rounded hover:bg-muted/80">
                Reset Period
              </button>
            </div>
          ))
        )}
      </div>
    </div>
  );
};

export default Budgets;
