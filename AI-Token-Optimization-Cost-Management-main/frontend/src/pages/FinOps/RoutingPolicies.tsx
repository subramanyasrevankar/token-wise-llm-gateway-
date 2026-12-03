import React, { useEffect, useState } from 'react';
import { useApi } from '../../hooks/useApi';
import type { RoutingPolicyItem } from '../../types/api';

const RoutingPolicies: React.FC = () => {
  const { request } = useApi();
  const [policies, setPolicies] = useState<RoutingPolicyItem[]>([]);
  const [name, setName] = useState('');
  const [taskCategory, setTaskCategory] = useState('*');
  const [strategy, setStrategy] = useState('balanced');
  const [minTier, setMinTier] = useState('economy');

  const load = async () => {
    const res = await request<{ policies: RoutingPolicyItem[] }>('/api/v1/routing/policies', 'GET');
    if (res.data && !res.error) setPolicies(res.data.policies);
  };

  useEffect(() => {
    load();
  }, []);

  const createPolicy = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim()) return;
    const res = await request('/api/v1/routing/policies', 'POST', {
      name: name.trim(),
      task_category: taskCategory,
      strategy,
      min_quality_tier: minTier,
    });
    if (!res.error) {
      setName('');
      load();
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold">Routing Policies</h1>
        <p className="text-sm text-muted-foreground">Configure task-aware model selection strategies and quality constraints</p>
      </div>

      <form onSubmit={createPolicy} className="bg-card border border-border rounded-lg p-6 grid grid-cols-1 md:grid-cols-5 gap-3 items-end">
        <div>
          <label className="block text-xs text-muted-foreground mb-1">Policy Name</label>
          <input value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. code-quality" className="w-full p-2 bg-input border border-input rounded-md text-sm" />
        </div>
        <div>
          <label className="block text-xs text-muted-foreground mb-1">Task Category</label>
          <select value={taskCategory} onChange={(e) => setTaskCategory(e.target.value)} className="w-full p-2 bg-input border border-input rounded-md text-sm">
            <option value="*">All (*)</option>
            <option value="simple_qa">simple_qa</option>
            <option value="summarization">summarization</option>
            <option value="classification">classification</option>
            <option value="code_generation">code_generation</option>
            <option value="data_analysis">data_analysis</option>
            <option value="reasoning">reasoning</option>
            <option value="creative_generation">creative_generation</option>
          </select>
        </div>
        <div>
          <label className="block text-xs text-muted-foreground mb-1">Strategy</label>
          <select value={strategy} onChange={(e) => setStrategy(e.target.value)} className="w-full p-2 bg-input border border-input rounded-md text-sm">
            <option value="balanced">balanced</option>
            <option value="cost_optimized">cost_optimized</option>
            <option value="quality_first">quality_first</option>
            <option value="latency_first">latency_first</option>
          </select>
        </div>
        <div>
          <label className="block text-xs text-muted-foreground mb-1">Min Quality Tier</label>
          <select value={minTier} onChange={(e) => setMinTier(e.target.value)} className="w-full p-2 bg-input border border-input rounded-md text-sm">
            <option value="economy">economy</option>
            <option value="standard">standard</option>
            <option value="flagship">flagship</option>
          </select>
        </div>
        <button type="submit" className="px-4 py-2 bg-primary text-primary-foreground rounded-md text-sm">Add Policy</button>
      </form>

      <div className="bg-card border border-border rounded-lg overflow-x-auto">
        <table className="w-full text-sm">
          <thead>
            <tr className="bg-muted text-left text-xs uppercase text-muted-foreground">
              <th className="px-4 py-3">Name</th>
              <th className="px-4 py-3">Category</th>
              <th className="px-4 py-3">Strategy</th>
              <th className="px-4 py-3">Min Tier</th>
              <th className="px-4 py-3">Priority</th>
              <th className="px-4 py-3">Active</th>
            </tr>
          </thead>
          <tbody>
            {policies.length === 0 ? (
              <tr><td colSpan={6} className="px-4 py-6 text-center text-muted-foreground">No custom policies configured (using default balanced router).</td></tr>
            ) : (
              policies.map((p) => (
                <tr key={p.id} className="border-t border-border">
                  <td className="px-4 py-3 font-medium">{p.name}</td>
                  <td className="px-4 py-3">{p.task_category}</td>
                  <td className="px-4 py-3">{p.strategy}</td>
                  <td className="px-4 py-3">{p.min_quality_tier}</td>
                  <td className="px-4 py-3">{p.priority}</td>
                  <td className="px-4 py-3">{p.is_active ? 'Yes' : 'No'}</td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
};

export default RoutingPolicies;
