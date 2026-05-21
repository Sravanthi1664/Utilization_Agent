"use client";

import React, { useState, useEffect, useCallback } from 'react';
import {
  PlayCircle, Users, AlertTriangle, TrendingUp, TrendingDown,
  Minus, BarChart3, Activity, RefreshCw, ArrowUpRight, ArrowDownRight,
  FileSpreadsheet, Zap, Target, Brain, Sparkles, ShieldAlert, TrendingUp as TU, DollarSign, ChevronRight, Loader2
} from 'lucide-react';
import {
  BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer,
  Legend, ReferenceLine, AreaChart, Area, PieChart, Pie, Cell
} from 'recharts';

const API = 'http://localhost:8000';

export default function Dashboard() {
  const [pipelineStatus, setPipelineStatus] = useState<any>({ status: 'idle' });
  const [summaryData, setSummaryData] = useState<any[]>([]);
  const [trendData, setTrendData] = useState<any[]>([]);
  const [timeseriesData, setTimeseriesData] = useState<any[]>([]);
  const [periods, setPeriods] = useState<string[]>([]);
  const [selectedPeriod, setSelectedPeriod] = useState<string>('');
  const [loading, setLoading] = useState(true);
  const [kpis, setKpis] = useState({ totalEmployees: 0, avgUtil: 0, avgBillable: 0, benchCount: 0, flaggedCount: 0 });
  const [prevKpis, setPrevKpis] = useState<any>(null);
  const [llmInsights, setLlmInsights] = useState<any>(null);
  const [llmLoading, setLlmLoading] = useState(false);
  const [llmError, setLlmError] = useState<string | null>(null);

  const fetchLLMInsights = async () => {
    setLlmLoading(true);
    setLlmError(null);
    try {
      const res = await fetch(`${API}/analytics/llm`, { method: 'POST' });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || `HTTP ${res.status}`);
      }
      setLlmInsights(await res.json());
    } catch (e: any) {
      setLlmError(e.message || 'Failed to fetch AI insights');
    } finally {
      setLlmLoading(false);
    }
  };

  const fetchDashboardData = useCallback(async () => {
    setLoading(true);
    try {
      const [statusRes, periodsRes, tsRes] = await Promise.all([
        fetch(`${API}/pipeline-status`),
        fetch(`${API}/utilization/periods`),
        fetch(`${API}/utilization/timeseries`),
      ]);
      const statusJson = await statusRes.json();
      setPipelineStatus(statusJson);

      const periodsJson = await periodsRes.json();
      const p = periodsJson.periods || [];
      setPeriods(p);
      const period = selectedPeriod || (p.length > 0 ? p[0] : '');
      if (!selectedPeriod && period) setSelectedPeriod(period);

      const tsJson = await tsRes.json();
      setTimeseriesData(tsJson.data || []);

      // Fetch summary for SSL dimension (most useful for RM)
      const summaryUrl = `${API}/utilization/summary?dimension=ssl${period ? `&period=${period}` : ''}`;
      const summaryRes = await fetch(summaryUrl);
      const summaryJson = await summaryRes.json();
      const data = summaryJson.data || [];
      setSummaryData(data);

      // Compute KPIs
      const totalEmp = data.reduce((s: number, d: any) => s + (d.headcount || 0), 0);
      const avgUtil = data.length > 0
        ? data.reduce((s: number, d: any) => s + (d.avg_utilization_pct || 0), 0) / data.length
        : 0;
      const avgBillable = data.length > 0
        ? data.reduce((s: number, d: any) => s + (d.avg_billable_utilization_pct || 0), 0) / data.length
        : 0;
      const benchCount = data.reduce((s: number, d: any) => s + (d.bench_count || 0), 0);
      const flaggedCount = data.reduce((s: number, d: any) => s + (d.low_util_count || 0), 0);
      setKpis({ totalEmployees: totalEmp, avgUtil: Math.round(avgUtil), avgBillable: Math.round(avgBillable), benchCount, flaggedCount });

      // Previous period comparison
      const ts = tsJson.data || [];
      if (ts.length >= 2) {
        const latest = ts[ts.length - 1];
        const prev = ts[ts.length - 2];
        setPrevKpis({
          utilDelta: +(latest.avg_utilization_pct - prev.avg_utilization_pct).toFixed(1),
          billableDelta: +(latest.avg_billable_pct - prev.avg_billable_pct).toFixed(1),
          headcountDelta: latest.headcount - prev.headcount,
          benchDelta: latest.bench_count - prev.bench_count,
          prevPeriod: prev.period,
        });
      }

      // Trends
      const trendRes = await fetch(`${API}/utilization/trend?dimension=ssl`);
      const trendJson = await trendRes.json();
      setTrendData(trendJson.data || []);

    } catch (e) {
      console.error("Failed to fetch", e);
    } finally {
      setLoading(false);
    }
  }, [selectedPeriod]);

  useEffect(() => { fetchDashboardData(); }, [fetchDashboardData]);

  const runPipeline = async () => {
    try {
      await fetch(`${API}/run-pipeline`, { method: 'POST' });
      setPipelineStatus({ status: 'running' });
      const interval = setInterval(async () => {
        const res = await fetch(`${API}/pipeline-status`);
        const json = await res.json();
        setPipelineStatus(json);
        if (json.status === 'complete' || json.status === 'failed') {
          clearInterval(interval);
          fetchDashboardData();
        }
      }, 500); // Poll faster to see the node streaming
    } catch (e) { console.error(e); }
  };

  // Worst 5 SSLs
  const worst5 = [...summaryData]
    .filter(d => (d.avg_utilization_pct || 0) > 0)
    .sort((a, b) => (a.avg_utilization_pct || 0) - (b.avg_utilization_pct || 0))
    .slice(0, 5);

  // Pie
  const pieData = [
    { name: 'Above 75%', value: summaryData.filter(d => (d.avg_utilization_pct || 0) >= 75).length, color: '#22C55E' },
    { name: 'Below 75%', value: summaryData.filter(d => (d.avg_utilization_pct || 0) < 75 && (d.avg_utilization_pct || 0) > 0).length, color: '#EF4444' },
    { name: 'On Bench', value: summaryData.filter(d => (d.bench_count || 0) > 0).length, color: '#F59E0B' },
  ].filter(d => d.value > 0);

  const formatDelta = (val: number) => {
    if (val > 0) return <span style={{ color: 'var(--success)', fontSize: '0.8rem', fontWeight: 600 }}><ArrowUpRight size={14} style={{ verticalAlign: 'middle' }} /> +{val}</span>;
    if (val < 0) return <span style={{ color: 'var(--danger)', fontSize: '0.8rem', fontWeight: 600 }}><ArrowDownRight size={14} style={{ verticalAlign: 'middle' }} /> {val}</span>;
    return <span style={{ color: 'var(--text-tertiary)', fontSize: '0.8rem' }}>—</span>;
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '1.5rem' }}>

      {/* Header */}
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
        <div>
          <h2 style={{ fontSize: '1.75rem', fontWeight: 700, marginBottom: '0.25rem', letterSpacing: '-0.025em' }}>
            Historical Utilization Overview
          </h2>
        </div>
        <div style={{ display: 'flex', gap: '0.75rem', alignItems: 'center' }}>
          <a href={`${API}/export/xlsx`} className="btn-primary" style={{ background: 'var(--bg-tertiary)', color: 'var(--text-primary)', boxShadow: 'var(--shadow-sm)', textDecoration: 'none' }}>
            <FileSpreadsheet size={16} /> Export XLSX
          </a>
          <button onClick={fetchDashboardData} className="btn-primary" style={{ background: 'var(--bg-tertiary)', color: 'var(--text-primary)', boxShadow: 'var(--shadow-sm)' }}>
            <RefreshCw size={16} />
          </button>
          <button onClick={runPipeline} disabled={pipelineStatus.status !== 'idle' && pipelineStatus.status !== 'complete' && pipelineStatus.status !== 'failed'} className="btn-primary">
            {pipelineStatus.status.startsWith('running') ? (
              <div style={{ width: 16, height: 16, border: '2px solid white', borderTopColor: 'transparent', borderRadius: '50%', animation: 'spin 1s linear infinite' }} />
            ) : <PlayCircle size={16} />}
            {pipelineStatus.status.startsWith('running') ? (
              pipelineStatus.status.includes(':') 
                ? `Running: ${pipelineStatus.status.split(':')[1].replace(/_/g, ' ')}` 
                : 'Processing...'
            ) : 'Run Pipeline'}
          </button>
        </div>
      </div>

      {/* Attention Banner — Worst 5 SSLs */}
      {worst5.length > 0 && (
        <div style={{
          padding: '1rem 1.5rem', borderRadius: 'var(--radius-xl)',
          background: 'linear-gradient(135deg, #FEF2F2, #FFF1F2)',
          border: '1px solid var(--danger-border)',
          display: 'flex', alignItems: 'center', gap: '1rem',
        }}>
          <div style={{ padding: '0.5rem', background: 'var(--danger-bg)', borderRadius: 'var(--radius-md)' }}>
            <Zap size={20} color="var(--danger)" />
          </div>
          <div style={{ flex: 1 }}>
            <p style={{ fontWeight: 700, fontSize: '0.9rem', color: 'var(--danger)', marginBottom: '0.35rem' }}>
              Needs Immediate Attention
            </p>
            <div style={{ display: 'flex', gap: '1.25rem', flexWrap: 'wrap' }}>
              {worst5.map((d, i) => (
                <span key={i} style={{ fontSize: '0.8rem', color: 'var(--text-primary)' }}>
                  <strong>{String(d.dimension_value || '').slice(0, 20)}</strong>
                  <span style={{ color: 'var(--danger)', fontWeight: 700, marginLeft: '0.35rem' }}>
                    {(d.avg_utilization_pct || 0).toFixed(0)}%
                  </span>
                  <span style={{ color: 'var(--text-tertiary)', marginLeft: '0.25rem' }}>
                    ({d.headcount || 0} people)
                  </span>
                </span>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* Period Filter */}
      <div style={{ display: 'flex', gap: '0.75rem', alignItems: 'center' }}>
        <select value={selectedPeriod} onChange={e => setSelectedPeriod(e.target.value)} style={selectStyle}>
          <option value="">All Periods</option>
          {periods.map(p => <option key={p} value={p}>{p}</option>)}
        </select>
        {pipelineStatus.status !== 'idle' && (
          <span className={`badge-${pipelineStatus.status === 'complete' ? 'improving' : pipelineStatus.status === 'failed' ? 'declining' : 'stable'}`}>
            {pipelineStatus.status === 'running' && <div style={{ width: 8, height: 8, borderRadius: '50%', background: 'currentColor', animation: 'pulse 1.5s infinite' }} />}
            {pipelineStatus.status}
          </span>
        )}
      </div>

      {/* KPI Cards with Period Deltas */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(5, 1fr)', gap: '1rem' }}>
        <KPICard title="Total Employees" value={kpis.totalEmployees}
          icon={<Users size={22} />} color="var(--accent-primary)" bgColor="var(--accent-primary-light)"
          delta={prevKpis ? formatDelta(prevKpis.headcountDelta) : null}
          subtitle={prevKpis ? `vs ${prevKpis.prevPeriod}` : undefined} />
        <KPICard title="Avg Utilization" value={`${kpis.avgUtil}%`}
          icon={<Activity size={22} />}
          color={kpis.avgUtil >= 75 ? 'var(--success)' : 'var(--danger)'}
          bgColor={kpis.avgUtil >= 75 ? 'var(--success-bg)' : 'var(--danger-bg)'}
          delta={prevKpis ? formatDelta(prevKpis.utilDelta) : null}
          subtitle={prevKpis ? `vs ${prevKpis.prevPeriod}` : undefined} />
        <KPICard title="Billable Util" value={`${kpis.avgBillable}%`}
          icon={<Target size={22} />}
          color={kpis.avgBillable >= 60 ? 'var(--success)' : 'var(--warning)'}
          bgColor={kpis.avgBillable >= 60 ? 'var(--success-bg)' : 'var(--warning-bg)'}
          delta={prevKpis ? formatDelta(prevKpis.billableDelta) : null}
          subtitle={prevKpis ? `vs ${prevKpis.prevPeriod}` : undefined} />
        <KPICard title="On Bench" value={kpis.benchCount}
          icon={<Minus size={22} />} color="var(--warning)" bgColor="var(--warning-bg)"
          delta={prevKpis ? formatDelta(-prevKpis.benchDelta) : null}
          subtitle={prevKpis ? `vs ${prevKpis.prevPeriod}` : undefined} />
        <KPICard title="Below 75%" value={kpis.flaggedCount}
          icon={<AlertTriangle size={22} />} color="var(--danger)" bgColor="var(--danger-bg)" />
      </div>

      {/* Billable vs Non-Billable Area Chart (Spec Requirement) */}
      <div className="card">
        <h3 style={{ fontSize: '1rem', fontWeight: 600, marginBottom: '1.25rem' }}>
          Billable vs Non-Billable Utilization — Monthly Trend
        </h3>
        <div style={{ height: '300px' }}>
          {timeseriesData.length > 0 ? (
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={timeseriesData} margin={{ top: 5, right: 20, left: 0, bottom: 5 }}>
                <defs>
                  <linearGradient id="gradBillable" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#8B5CF6" stopOpacity={0.4} />
                    <stop offset="95%" stopColor="#8B5CF6" stopOpacity={0} />
                  </linearGradient>
                  <linearGradient id="gradNonBillable" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#F59E0B" stopOpacity={0.4} />
                    <stop offset="95%" stopColor="#F59E0B" stopOpacity={0} />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 3" stroke="var(--glass-border)" />
                <XAxis dataKey="period" stroke="var(--text-secondary)" fontSize={12} />
                <YAxis stroke="var(--text-secondary)" fontSize={12} domain={[0, 100]} />
                <Tooltip contentStyle={tooltipStyle} />
                <Legend wrapperStyle={{ fontSize: '0.8rem' }} />
                <ReferenceLine y={75} stroke="var(--danger)" strokeDasharray="6 4" strokeWidth={2} label={{ value: '75% Target', position: 'right', fill: 'var(--danger)', fontSize: 11 }} />
                <Area type="monotone" dataKey="avg_billable_pct" name="Billable %" stackId="1" stroke="#8B5CF6" strokeWidth={2} fill="url(#gradBillable)" dot={{ r: 4, fill: '#8B5CF6', stroke: 'white', strokeWidth: 2 }} />
                <Area type="monotone" dataKey="avg_nonbillable_pct" name="Non-Billable %" stackId="1" stroke="#F59E0B" strokeWidth={2} fill="url(#gradNonBillable)" dot={{ r: 4, fill: '#F59E0B', stroke: 'white', strokeWidth: 2 }} />
              </AreaChart>
            </ResponsiveContainer>
          ) : <EmptyState loading={loading} />}
        </div>
      </div>

      {/* Charts Row */}
      <div style={{ display: 'grid', gridTemplateColumns: '2fr 1fr', gap: '1rem' }}>
        {/* Bar Chart by SSL */}
        <div className="card">
          <h3 style={{ fontSize: '1rem', fontWeight: 600, marginBottom: '1.25rem' }}>
            Utilization by SSL
          </h3>
          <div style={{ height: '320px' }}>
            {summaryData.length > 0 ? (
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={summaryData.slice(0, 15).map(d => ({
                  name: String(d.dimension_value || '').length > 18 ? String(d.dimension_value).slice(0, 18) + '...' : String(d.dimension_value || 'N/A'),
                  'Avg Utilization': d.avg_utilization_pct || 0,
                }))} margin={{ top: 5, right: 20, left: 0, bottom: 5 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="var(--glass-border)" />
                  <XAxis dataKey="name" stroke="var(--text-secondary)" fontSize={11} tick={{ fill: 'var(--text-secondary)' }} angle={-20} textAnchor="end" height={60} />
                  <YAxis stroke="var(--text-secondary)" fontSize={11} tick={{ fill: 'var(--text-secondary)' }} />
                  <Tooltip contentStyle={tooltipStyle} />
                  <ReferenceLine y={75} stroke="var(--danger)" strokeDasharray="6 4" strokeWidth={2} label={{ value: '75%', position: 'right', fill: 'var(--danger)', fontSize: 11 }} />
                  <Bar dataKey="Avg Utilization" fill="var(--accent-primary)" radius={[6, 6, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            ) : <EmptyState loading={loading} />}
          </div>
        </div>

        {/* Right Column */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
          {/* Donut */}
          <div className="card" style={{ flex: 1 }}>
            <h3 style={{ fontSize: '1rem', fontWeight: 600, marginBottom: '1rem' }}>Distribution</h3>
            <div style={{ height: '160px' }}>
              {pieData.length > 0 ? (
                <ResponsiveContainer width="100%" height="100%">
                  <PieChart>
                    <Pie data={pieData} cx="50%" cy="50%" innerRadius={40} outerRadius={65} paddingAngle={4} dataKey="value">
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
          </div>

          {/* AI Insights Panel */}
          <div className="card" style={{ flex: 1, display: 'flex', flexDirection: 'column', gap: '0.75rem', minHeight: 0 }}>
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
                <div style={{ padding: '0.4rem', background: 'linear-gradient(135deg, #7C3AED22, #4F46E522)', borderRadius: 'var(--radius-md)' }}>
                  <Brain size={16} color="#7C3AED" />
                </div>
                <h3 style={{ fontSize: '0.95rem', fontWeight: 700, background: 'linear-gradient(135deg, #7C3AED, #4F46E5)', WebkitBackgroundClip: 'text', WebkitTextFillColor: 'transparent' }}>AI Analyst</h3>
              </div>
              <button
                onClick={fetchLLMInsights}
                disabled={llmLoading}
                style={{ display: 'flex', alignItems: 'center', gap: '0.35rem', padding: '0.35rem 0.75rem', borderRadius: 'var(--radius-md)', border: '1px solid #7C3AED44', background: llmInsights ? '#7C3AED11' : 'linear-gradient(135deg, #7C3AED, #4F46E5)', color: llmInsights ? '#7C3AED' : 'white', fontSize: '0.75rem', fontWeight: 600, cursor: llmLoading ? 'wait' : 'pointer', transition: 'all 0.2s' }}
              >
                {llmLoading ? <Loader2 size={12} style={{ animation: 'spin 1s linear infinite' }} /> : <Sparkles size={12} />}
                {llmLoading ? 'Analysing...' : llmInsights ? 'Refresh' : 'Analyse'}
              </button>
            </div>

            {!llmInsights && !llmLoading && !llmError && (
              <div style={{ flex: 1, display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', gap: '0.75rem', padding: '1.5rem 1rem', textAlign: 'center' }}>
                <div style={{ width: 48, height: 48, borderRadius: '50%', background: 'linear-gradient(135deg, #7C3AED22, #4F46E522)', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
                  <Brain size={24} color="#7C3AED" />
                </div>
                <p style={{ fontSize: '0.8rem', color: 'var(--text-secondary)', lineHeight: 1.5 }}>Click <strong>Analyse</strong> for LLM-powered workforce insights — risks, billable leakage &amp; strategic actions.</p>
              </div>
            )}

            {llmLoading && (
              <div style={{ flex: 1, display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', gap: '0.5rem' }}>
                <div style={{ width: 36, height: 36, border: '3px solid #7C3AED33', borderTopColor: '#7C3AED', borderRadius: '50%', animation: 'spin 1s linear infinite' }} />
                <p style={{ fontSize: '0.75rem', color: 'var(--text-tertiary)' }}>AI is analysing your workforce data...</p>
              </div>
            )}

            {llmError && (
              <div style={{ padding: '0.75rem', borderRadius: 'var(--radius-md)', background: 'var(--danger-bg)', border: '1px solid var(--danger-border)', fontSize: '0.78rem', color: 'var(--danger)' }}>
                <strong>Error:</strong> {llmError}
              </div>
            )}

            {llmInsights && !llmLoading && (
              <div style={{ display: 'flex', flexDirection: 'column', gap: '0.65rem', overflowY: 'auto', flex: 1 }}>
                {/* Executive Summary */}
                <div style={{ padding: '0.6rem 0.75rem', borderRadius: 'var(--radius-md)', background: 'linear-gradient(135deg, #7C3AED0D, #4F46E50D)', border: '1px solid #7C3AED22' }}>
                  <p style={{ fontSize: '0.75rem', color: 'var(--text-secondary)', lineHeight: 1.55 }}>{llmInsights.executive_summary}</p>
                </div>

                {/* Critical Findings */}
                {llmInsights.critical_findings?.slice(0, 3).map((f: any, i: number) => (
                  <div key={i} style={{ display: 'flex', gap: '0.5rem', alignItems: 'flex-start' }}>
                    <div style={{ marginTop: 2, flexShrink: 0 }}>
                      {f.severity === 'critical' ? <ShieldAlert size={13} color="#EF4444" /> : f.severity === 'warning' ? <AlertTriangle size={13} color="#F59E0B" /> : <Sparkles size={13} color="#7C3AED" />}
                    </div>
                    <div>
                      <p style={{ fontSize: '0.75rem', fontWeight: 700, color: f.severity === 'critical' ? '#EF4444' : f.severity === 'warning' ? '#D97706' : '#7C3AED', marginBottom: '0.1rem' }}>{f.title}</p>
                      <p style={{ fontSize: '0.72rem', color: 'var(--text-secondary)', lineHeight: 1.45 }}>{f.detail}</p>
                    </div>
                  </div>
                ))}

                {/* Billable Analysis */}
                {llmInsights.billable_analysis && (
                  <div style={{ padding: '0.5rem 0.75rem', borderRadius: 'var(--radius-md)', background: '#FFF7ED', border: '1px solid #FDE68A', display: 'flex', gap: '0.4rem', alignItems: 'flex-start' }}>
                    <DollarSign size={13} color="#D97706" style={{ flexShrink: 0, marginTop: 1 }} />
                    <p style={{ fontSize: '0.72rem', color: '#92400E', lineHeight: 1.45 }}>{llmInsights.billable_analysis}</p>
                  </div>
                )}

                {/* Top Recommendation */}
                {llmInsights.strategic_recommendations?.[0] && (
                  <div style={{ padding: '0.5rem 0.75rem', borderRadius: 'var(--radius-md)', background: '#F0FDF4', border: '1px solid #BBF7D0', display: 'flex', gap: '0.4rem', alignItems: 'flex-start' }}>
                    <ChevronRight size={13} color="#16A34A" style={{ flexShrink: 0, marginTop: 1 }} />
                    <div>
                      <p style={{ fontSize: '0.73rem', fontWeight: 700, color: '#15803D', marginBottom: '0.1rem' }}>{llmInsights.strategic_recommendations[0].action}</p>
                      <p style={{ fontSize: '0.7rem', color: '#166534', lineHeight: 1.4 }}>{llmInsights.strategic_recommendations[0].rationale}</p>
                    </div>
                  </div>
                )}

                <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
                  <span style={{ fontSize: '0.65rem', color: 'var(--text-tertiary)', fontStyle: 'italic' }}>AI · Group-level only · No PII · Confidence: <strong>{llmInsights.confidence}</strong></span>
                </div>
              </div>
            )}
          </div>
        </div>
      </div>

    </div>
  );
}

/* ── Sub-components ──────────────────────────── */

function KPICard({ title, value, icon, color, bgColor, delta, subtitle }: {
  title: string; value: string | number; icon: React.ReactNode;
  color: string; bgColor: string; delta?: React.ReactNode; subtitle?: string;
}) {
  return (
    <div className="card animate-fade-in" style={{ display: 'flex', flexDirection: 'column', gap: '0.25rem' }}>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
        <p style={{ color: 'var(--text-secondary)', fontSize: '0.8rem', fontWeight: 500 }}>{title}</p>
        <div style={{ padding: '0.5rem', backgroundColor: bgColor, borderRadius: 'var(--radius-md)', color }}>
          {icon}
        </div>
      </div>
      <p style={{ fontSize: '1.75rem', fontWeight: 700, letterSpacing: '-0.025em', color }}>{value}</p>
      {delta && (
        <div style={{ display: 'flex', alignItems: 'center', gap: '0.35rem' }}>
          {delta}
          {subtitle && <span style={{ fontSize: '0.7rem', color: 'var(--text-tertiary)' }}>{subtitle}</span>}
        </div>
      )}
    </div>
  );
}

function TrendBadge({ direction }: { direction: string }) {
  if (direction === 'Improving') return <span className="badge-improving"><TrendingUp size={12} /> Improving</span>;
  if (direction === 'Declining') return <span className="badge-declining"><TrendingDown size={12} /> Declining</span>;
  return <span className="badge-stable"><Minus size={12} /> Stable</span>;
}

function EmptyState({ loading }: { loading: boolean }) {
  return (
    <div style={{ display: 'flex', height: '100%', alignItems: 'center', justifyContent: 'center', flexDirection: 'column', gap: '0.5rem' }}>
      <BarChart3 size={32} color="var(--text-tertiary)" />
      <p style={{ color: 'var(--text-tertiary)', fontSize: '0.85rem' }}>
        {loading ? 'Loading...' : 'No data available. Run the pipeline.'}
      </p>
    </div>
  );
}

const selectStyle: React.CSSProperties = {
  padding: '0.5rem 0.9rem', borderRadius: 'var(--radius-md)',
  border: '1px solid var(--glass-border)', background: 'var(--bg-secondary)',
  color: 'var(--text-primary)', fontSize: '0.85rem', fontWeight: 500, cursor: 'pointer',
};

const tooltipStyle = { background: 'var(--bg-secondary)', border: '1px solid var(--glass-border)', borderRadius: 'var(--radius-md)', fontSize: '0.8rem' };
