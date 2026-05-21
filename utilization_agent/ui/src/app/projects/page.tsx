"use client";

import React, { useState, useEffect, useCallback } from 'react';
import {
  FolderKanban, AlertTriangle, Users, BarChart3,
  TrendingDown, Clock, Shield
} from 'lucide-react';
import {
  BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer,
  Legend, ReferenceLine, PieChart, Pie, Cell
} from 'recharts';

const API = 'http://localhost:8000';

export default function ProjectsPage() {
  const [projectData, setProjectData] = useState<any[]>([]);
  const [rolloffData, setRolloffData] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);

  const fetchData = useCallback(async () => {
    setLoading(true);
    try {
      const [projRes, rolloffRes] = await Promise.all([
        fetch(`${API}/utilization/summary?dimension=project`),
        fetch(`${API}/forecast/rolloff`),
      ]);
      const projJson = await projRes.json();
      const rolloffJson = await rolloffRes.json();
      setProjectData(projJson.data || []);
      setRolloffData(rolloffJson.data || []);
    } catch (e) {
      console.error("Failed to fetch project data", e);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { fetchData(); }, [fetchData]);

  // Billing type distribution
  const billingDist = projectData.reduce((acc: Record<string, number>, d) => {
    const bt = d.billing_type || d.dimension_value?.includes('Internal') ? 'Internal' : 'T&M';
    acc[bt] = (acc[bt] || 0) + 1;
    return acc;
  }, {} as Record<string, number>);

  const pieData = Object.entries(billingDist).map(([name, value]) => ({
    name,
    value,
    color: name === 'Internal' ? '#F59E0B' : name === 'Fixed Price' ? '#8B5CF6' : '#22C55E',
  }));

  // KPIs
  const totalProjects = projectData.length;
  const avgUtil = totalProjects > 0
    ? projectData.reduce((s, d) => s + (d.avg_utilization_pct || 0), 0) / totalProjects
    : 0;
  const lowUtilProjects = projectData.filter(d => (d.avg_utilization_pct || 0) < 75).length;
  const rolloffCount = rolloffData.length;

  // Chart data
  const chartData = [...projectData]
    .sort((a, b) => (b.avg_utilization_pct || 0) - (a.avg_utilization_pct || 0))
    .slice(0, 15)
    .map(d => ({
      name: String(d.dimension_value || '').length > 18
        ? String(d.dimension_value).slice(0, 18) + '...'
        : String(d.dimension_value || 'N/A'),
      'Utilization %': d.avg_utilization_pct || 0,
      'Headcount': d.headcount || 0,
    }));

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '1.5rem' }}>

      {/* Header */}
      <div>
        <h2 style={{ fontSize: '1.75rem', fontWeight: 700, letterSpacing: '-0.025em', marginBottom: '0.25rem' }}>
          Project Utilization View
        </h2>
        <p style={{ color: 'var(--text-secondary)', fontSize: '0.875rem' }}>
          Utilization metrics by project with roll-off risk indicators
        </p>
      </div>

      {/* KPI Cards */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: '1rem' }}>
        <KPICard title="Total Projects" value={totalProjects} icon={<FolderKanban size={22} />}
          color="var(--accent-primary)" bgColor="var(--accent-primary-light)" />
        <KPICard title="Avg Project Util" value={`${avgUtil.toFixed(1)}%`} icon={<BarChart3 size={22} />}
          color={avgUtil >= 75 ? 'var(--success)' : 'var(--danger)'} bgColor={avgUtil >= 75 ? 'var(--success-bg)' : 'var(--danger-bg)'} />
        <KPICard title="Below 75% Target" value={lowUtilProjects} icon={<TrendingDown size={22} />}
          color="var(--danger)" bgColor="var(--danger-bg)" />
        <KPICard title="Roll-off Alerts" value={rolloffCount} icon={<Clock size={22} />}
          color="var(--warning)" bgColor="var(--warning-bg)" />
      </div>

      {/* Charts Row */}
      <div style={{ display: 'grid', gridTemplateColumns: '2fr 1fr', gap: '1rem' }}>

        {/* Project Utilization Bar */}
        <div className="card">
          <h3 style={{ fontSize: '1rem', fontWeight: 600, marginBottom: '1.25rem' }}>
            Utilization by Project
          </h3>
          <div style={{ height: '350px' }}>
            {chartData.length > 0 ? (
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={chartData} margin={{ top: 5, right: 20, left: 0, bottom: 20 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="var(--glass-border)" />
                  <XAxis dataKey="name" stroke="var(--text-secondary)" fontSize={11} tick={{ fill: 'var(--text-secondary)' }} angle={-25} textAnchor="end" height={70} />
                  <YAxis stroke="var(--text-secondary)" fontSize={11} tick={{ fill: 'var(--text-secondary)' }} />
                  <Tooltip contentStyle={tooltipStyle} />
                  <Legend wrapperStyle={{ fontSize: '0.8rem' }} />
                  <ReferenceLine y={75} stroke="var(--danger)" strokeDasharray="6 4" strokeWidth={2} />
                  <Bar dataKey="Utilization %" fill="var(--accent-primary)" radius={[6, 6, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            ) : <EmptyState loading={loading} />}
          </div>
        </div>

        {/* Billing Type Donut */}
        <div className="card" style={{ display: 'flex', flexDirection: 'column' }}>
          <h3 style={{ fontSize: '1rem', fontWeight: 600, marginBottom: '1rem' }}>Billing Type Distribution</h3>
          <div style={{ height: '200px' }}>
            {pieData.length > 0 ? (
              <ResponsiveContainer width="100%" height="100%">
                <PieChart>
                  <Pie data={pieData} cx="50%" cy="50%" innerRadius={50} outerRadius={75} paddingAngle={4} dataKey="value">
                    {pieData.map((entry, i) => <Cell key={i} fill={entry.color} />)}
                  </Pie>
                  <Tooltip contentStyle={tooltipStyle} />
                </PieChart>
              </ResponsiveContainer>
            ) : <EmptyState loading={loading} />}
          </div>
          <div style={{ display: 'flex', justifyContent: 'center', gap: '1rem', marginTop: '0.5rem', flexWrap: 'wrap' }}>
            {pieData.map((d, i) => (
              <span key={i} style={{ display: 'flex', alignItems: 'center', gap: '0.35rem', fontSize: '0.75rem', color: 'var(--text-secondary)' }}>
                <span style={{ width: 8, height: 8, borderRadius: '50%', background: d.color, display: 'inline-block' }} />
                {d.name} ({d.value})
              </span>
            ))}
          </div>

          {/* Roll-off Risk Mini */}
          {rolloffCount > 0 && (
            <div style={{ marginTop: '1.5rem', padding: '1rem', background: 'var(--danger-bg)', borderRadius: 'var(--radius-md)', border: '1px solid var(--danger-border)' }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', marginBottom: '0.5rem' }}>
                <Shield size={16} color="var(--danger)" />
                <span style={{ fontWeight: 600, fontSize: '0.85rem', color: 'var(--danger)' }}>Roll-off Alerts</span>
              </div>
              <p style={{ fontSize: '0.8rem', color: 'var(--text-secondary)' }}>
                {rolloffCount} groups have upcoming roll-offs within 30–90 days
              </p>
            </div>
          )}
        </div>
      </div>

      {/* Project Cards Grid */}
      <div className="card">
        <h3 style={{ fontSize: '1rem', fontWeight: 600, marginBottom: '1rem' }}>All Projects</h3>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(280px, 1fr))', gap: '1rem' }}>
          {projectData.length > 0 ? projectData.map((d, i) => {
            const util = d.avg_utilization_pct || 0;
            const isLow = util < 75;
            return (
              <div key={i} className="animate-fade-in" style={{
                padding: '1rem 1.25rem',
                borderRadius: 'var(--radius-lg)',
                background: 'var(--bg-secondary)',
                border: '1px solid var(--glass-border)',
                borderLeft: `4px solid ${isLow ? 'var(--danger)' : 'var(--success)'}`,
                transition: 'all 0.2s',
                animationDelay: `${i * 0.03}s`,
              }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.5rem' }}>
                  <span style={{ fontWeight: 600, fontSize: '0.9rem', color: 'var(--text-primary)' }}>
                    {String(d.dimension_value || 'N/A').slice(0, 25)}
                  </span>
                  <span style={{ fontWeight: 700, fontSize: '1.1rem', color: isLow ? 'var(--danger)' : 'var(--success)' }}>
                    {util.toFixed(1)}%
                  </span>
                </div>
                <div style={{ display: 'flex', gap: '1rem', fontSize: '0.75rem', color: 'var(--text-secondary)' }}>
                  <span><Users size={12} style={{ verticalAlign: 'middle' }} /> {d.headcount || 0}</span>
                  <span>Bench: {d.bench_count || 0}</span>
                  {(d.low_util_count || 0) > 0 && (
                    <span style={{ color: 'var(--danger)' }}>
                      <AlertTriangle size={12} style={{ verticalAlign: 'middle' }} /> {d.low_util_count} flagged
                    </span>
                  )}
                </div>
              </div>
            );
          }) : (
            <p style={{ textAlign: 'center', color: 'var(--text-tertiary)', padding: '2rem', gridColumn: '1 / -1' }}>
              {loading ? 'Loading...' : 'No project data. Run the pipeline.'}
            </p>
          )}
        </div>
      </div>
    </div>
  );
}

function KPICard({ title, value, icon, color, bgColor }: { title: string; value: string | number; icon: React.ReactNode; color: string; bgColor: string }) {
  return (
    <div className="card animate-fade-in" style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
      <div>
        <p style={{ color: 'var(--text-secondary)', fontSize: '0.8rem', fontWeight: 500, marginBottom: '0.35rem' }}>{title}</p>
        <p style={{ fontSize: '1.75rem', fontWeight: 700, letterSpacing: '-0.025em', color }}>{value}</p>
      </div>
      <div style={{ padding: '0.75rem', backgroundColor: bgColor, borderRadius: 'var(--radius-lg)', color }}>{icon}</div>
    </div>
  );
}

function EmptyState({ loading }: { loading: boolean }) {
  return (
    <div style={{ display: 'flex', height: '100%', alignItems: 'center', justifyContent: 'center', flexDirection: 'column', gap: '0.5rem' }}>
      <FolderKanban size={32} color="var(--text-tertiary)" />
      <p style={{ color: 'var(--text-tertiary)', fontSize: '0.85rem' }}>
        {loading ? 'Loading...' : 'No data available.'}
      </p>
    </div>
  );
}

const tooltipStyle = { background: 'var(--bg-secondary)', border: '1px solid var(--glass-border)', borderRadius: 'var(--radius-md)', fontSize: '0.8rem' };
