"use client";

import React, { useState, useEffect, useCallback } from 'react';
import {
  Users, AlertTriangle, Coffee, Zap,
  Target, ChevronRight, RefreshCw, BarChart3,
  UserMinus, Flame, Eye, CheckCircle, Clock, ArrowUpRight,
} from 'lucide-react';

const API = 'http://localhost:8000';

// ─── Types ────────────────────────────────────────────────────
interface ExecSummary {
  latest_period: string;
  total_headcount: number;
  bench_count: number;
  burnout_risk_count: number;
  shadow_bench_count: number;
  low_util_count: number;
  avg_utilization_pct: number;
  avg_billable_utilization_pct: number;
  billable_gap_pct: number;
  top_insights: Insight[];
}

interface Insight {
  category: string;
  description: string;
  recommended_action: string;
  affected_group: string;
  affected_headcount: number;
  utilization_gap_pct: number;
  priority_score: number;
  priority_rank: number;
  source: string;
}

interface Employee {
  employee_id: string;
  employee_name: string;
  grade: string;
  rm: string;
  ssl: string;
  utilization_pct: number;
  billable_utilization_pct: number;
  bench_flag: boolean;
  period: string;
}

interface ForecastRecord {
  period: string;
  dimension: string;
  dimension_value: string;
  projected_utilization_pct: number;
  risk_category: string;
  trend_direction: string;
  llm_narrative: string;
  llm_intervention: string;
  llm_urgency: string;
  llm_enriched: boolean;
}

type ActiveTab = 'briefing' | 'bench' | 'burnout' | 'shadow' | 'forecast_llm';

// ─── Category color helper ─────────────────────────────────────
function getCategoryColor(category: string): string {
  const map: Record<string, string> = {
    'Bench Deployment': '#F59E0B',
    'Underutilization': '#EF4444',
    'Cross-Training': '#22C55E',
    'Reallocation': '#7C3AED',
  };
  return map[category] || '#7C3AED';
}

// ─── Metric Card ──────────────────────────────────────────────
function MetricCard({ icon: Icon, label, value, sub, color, pulse }: {
  icon: React.ElementType; label: string; value: string | number;
  sub?: string; color: string; pulse?: boolean;
}) {
  return (
    <div className="card" style={{ display: 'flex', alignItems: 'flex-start', gap: '1rem', position: 'relative', overflow: 'hidden' }}>
      <div style={{ padding: '0.75rem', borderRadius: 'var(--radius-lg)', background: color + '18', flexShrink: 0, position: 'relative' }}>
        <Icon size={22} color={color} />
        {pulse && (
          <span style={{
            position: 'absolute', top: 2, right: 2, width: 8, height: 8,
            borderRadius: '50%', background: color, boxShadow: `0 0 8px ${color}`,
            animation: 'pulseGlow 2s ease-in-out infinite',
          }} />
        )}
      </div>
      <div>
        <p style={{ fontSize: '2rem', fontWeight: 800, color, lineHeight: 1, marginBottom: '0.2rem' }}>{value}</p>
        <p style={{ fontWeight: 600, fontSize: '0.875rem', color: 'var(--text-primary)', marginBottom: '0.15rem' }}>{label}</p>
        {sub && <p style={{ fontSize: '0.75rem', color: 'var(--text-tertiary)' }}>{sub}</p>}
      </div>
    </div>
  );
}

// ─── Quick Stat Card ──────────────────────────────────────────
function QuickStatCard({ title, value, desc, color, icon: Icon, onClick }: {
  title: string; value: number; desc: string; color: string;
  icon: React.ElementType; onClick: () => void;
}) {
  return (
    <div
      className="card"
      onClick={onClick}
      style={{ cursor: 'pointer', transition: 'all 0.2s' }}
      onMouseEnter={e => { e.currentTarget.style.transform = 'translateY(-3px)'; }}
      onMouseLeave={e => { e.currentTarget.style.transform = 'translateY(0)'; }}
    >
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: '0.75rem' }}>
        <Icon size={20} color={color} />
        <ArrowUpRight size={16} color="var(--text-tertiary)" />
      </div>
      <p style={{ fontSize: '2rem', fontWeight: 800, color, marginBottom: '0.3rem' }}>{value}</p>
      <p style={{ fontWeight: 700, fontSize: '0.875rem', marginBottom: '0.4rem' }}>{title}</p>
      <p style={{ fontSize: '0.75rem', color: 'var(--text-tertiary)', lineHeight: 1.5 }}>{desc}</p>
    </div>
  );
}

// ─── Employee Table ────────────────────────────────────────────
function EmployeeTable({ data, accent, showBillable, loading }: {
  data: Employee[]; accent: string; showBillable: boolean; loading: boolean;
}) {
  if (loading) {
    return <div style={{ textAlign: 'center', padding: '2rem', color: 'var(--text-tertiary)' }}>Loading…</div>;
  }
  if (data.length === 0) {
    return (
      <div style={{ textAlign: 'center', padding: '2rem', color: 'var(--text-tertiary)' }}>
        <CheckCircle size={32} color="var(--success)" style={{ marginBottom: '0.5rem' }} />
        <p style={{ fontWeight: 600 }}>All clear — no employees flagged in this category.</p>
      </div>
    );
  }
  return (
    <div style={{ overflowX: 'auto', maxHeight: '480px', overflowY: 'auto' }}>
      <table className="data-table">
        <thead>
          <tr>
            <th>Employee</th>
            <th>Grade</th>
            <th>RM</th>
            <th>SSL</th>
            <th>Util %</th>
            {showBillable && <><th>Billable %</th><th>Gap</th></>}
            <th>Period</th>
          </tr>
        </thead>
        <tbody>
          {data.map((emp, i) => {
            const util = (emp.utilization_pct || 0).toFixed(1);
            const billable = (emp.billable_utilization_pct || 0).toFixed(1);
            const gap = ((emp.utilization_pct || 0) - (emp.billable_utilization_pct || 0)).toFixed(1);
            return (
              <tr key={i}>
                <td style={{ fontWeight: 600, fontSize: '0.875rem' }}>{emp.employee_name || emp.employee_id || 'N/A'}</td>
                <td>
                  <span style={{ padding: '0.2rem 0.6rem', borderRadius: '100px', background: accent + '18', color: accent, fontSize: '0.75rem', fontWeight: 700 }}>
                    {emp.grade || '—'}
                  </span>
                </td>
                <td style={{ color: 'var(--text-secondary)', fontSize: '0.8rem' }}>{emp.rm || '—'}</td>
                <td style={{ color: 'var(--text-secondary)', fontSize: '0.8rem' }}>{emp.ssl || '—'}</td>
                <td><span style={{ fontWeight: 700, color: accent }}>{util}%</span></td>
                {showBillable && (
                  <>
                    <td><span style={{ fontWeight: 600, color: 'var(--success)' }}>{billable}%</span></td>
                    <td>
                      <span style={{ padding: '0.15rem 0.5rem', borderRadius: '100px', background: 'var(--danger-bg)', color: 'var(--danger)', fontSize: '0.75rem', fontWeight: 700 }}>
                        -{gap}%
                      </span>
                    </td>
                  </>
                )}
                <td style={{ color: 'var(--text-tertiary)', fontSize: '0.8rem' }}>{emp.period}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

// ─── Main Page ────────────────────────────────────────────────
export default function InsightsPage() {
  const [activeTab, setActiveTab] = useState<ActiveTab>('briefing');
  const [summary, setSummary] = useState<ExecSummary | null>(null);
  const [benchData, setBenchData] = useState<Employee[]>([]);
  const [burnoutData, setBurnoutData] = useState<Employee[]>([]);
  const [shadowData, setShadowData] = useState<Employee[]>([]);
  const [insights, setInsights] = useState<Insight[]>([]);
  const [forecastNarratives, setForecastNarratives] = useState<ForecastRecord[]>([]);
  const [loading, setLoading] = useState(true);

  const fetchAll = useCallback(async () => {
    setLoading(true);
    try {
      const [summaryRes, benchRes, burnoutRes, shadowRes, insightsRes, forecastRes] = await Promise.all([
        fetch(`${API}/hr/executive-summary`),
        fetch(`${API}/hr/bench-capacity?limit=100`),
        fetch(`${API}/hr/burnout-watchlist?threshold_pct=100&limit=100`),
        fetch(`${API}/hr/shadow-bench?billable_max_pct=30&util_min_pct=50&limit=100`),
        fetch(`${API}/insights`),
        fetch(`${API}/forecast/llm`),
      ]);
      const [sumJson, benchJson, burnoutJson, shadowJson, insightsJson, forecastJson] = await Promise.all([
        summaryRes.json(),
        benchRes.json(),
        burnoutRes.json(),
        shadowRes.json(),
        insightsRes.json(),
        forecastRes.json(),
      ]);
      setSummary(sumJson);
      setBenchData(benchJson.data || []);
      setBurnoutData(burnoutJson.data || []);
      setShadowData(shadowJson.data || []);
      setInsights(insightsJson.data || []);
      setForecastNarratives(forecastJson.data || []);
    } catch (e) {
      console.error('Failed to fetch executive data', e);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { fetchAll(); }, [fetchAll]);

  const tabs: { key: ActiveTab; label: string; icon: React.ElementType; count?: number; accentColor: string }[] = [
    { key: 'briefing', label: 'Morning Briefing', icon: Coffee, accentColor: 'var(--accent-primary)' },
    { key: 'bench', label: 'Deployable Bench', icon: Users, count: benchData.length, accentColor: '#F59E0B' },
    { key: 'burnout', label: 'Burnout Watchlist', icon: Flame, count: burnoutData.length, accentColor: '#EF4444' },
    { key: 'shadow', label: 'Shadow Bench', icon: Eye, count: shadowData.length, accentColor: 'var(--violet-600)' },
    { key: 'forecast_llm', label: 'AI Forecast Intel', icon: Zap, count: forecastNarratives.length, accentColor: 'var(--success)' },
  ];

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '1.5rem' }}>

      {/* ── Header ───────────────────────────────────────────── */}
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
        <div>
          <h2 style={{ fontSize: '1.75rem', fontWeight: 700, letterSpacing: '-0.025em', marginBottom: '0.25rem' }}>
            Executive Insights
          </h2>
          <p style={{ color: 'var(--text-secondary)', fontSize: '0.875rem' }}>
            HR Intelligence Hub — Actionable workforce analytics for leadership
          </p>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: '0.75rem' }}>
          {summary?.latest_period && (
            <span style={{ padding: '0.4rem 0.9rem', borderRadius: 'var(--radius-md)', background: 'var(--bg-tertiary)', fontSize: '0.8rem', color: 'var(--text-secondary)', fontWeight: 600, display: 'flex', alignItems: 'center', gap: '0.4rem' }}>
              <Clock size={13} /> {summary.latest_period}
            </span>
          )}
          <button onClick={fetchAll} disabled={loading} className="btn-primary" style={{ background: 'var(--bg-tertiary)', color: 'var(--text-primary)', boxShadow: 'var(--shadow-sm)' }}>
            <RefreshCw size={16} style={{ animation: loading ? 'spin 1s linear infinite' : 'none' }} />
          </button>
        </div>
      </div>

      {/* ── KPI Strip ─────────────────────────────────────────── */}
      {summary && (
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(190px, 1fr))', gap: '1rem' }}>
          <MetricCard icon={Users} label="Total Headcount" value={summary.total_headcount} sub="Active in latest period" color="var(--accent-primary)" />
          <MetricCard icon={UserMinus} label="On Bench" value={summary.bench_count} sub="Immediately deployable" color="#F59E0B" pulse />
          <MetricCard icon={Flame} label="Burnout Risk" value={summary.burnout_risk_count} sub=">100% utilization" color="#EF4444" pulse={summary.burnout_risk_count > 0} />
          <MetricCard icon={Eye} label="Shadow Bench" value={summary.shadow_bench_count} sub="Busy but not billable" color="var(--violet-600)" />
          <MetricCard icon={AlertTriangle} label="Below Target" value={summary.low_util_count} sub="<75% utilization" color="#F59E0B" />
          <MetricCard icon={Target} label="Billable Gap" value={`${summary.billable_gap_pct}%`} sub="Revenue leakage metric" color="#EF4444" />
        </div>
      )}

      {/* ── Tabs ──────────────────────────────────────────────── */}
      <div style={{ display: 'flex', gap: '0', borderRadius: 'var(--radius-lg)', overflow: 'hidden', border: '1px solid var(--glass-border)', width: 'fit-content' }}>
        {tabs.map(tab => (
          <button key={tab.key} onClick={() => setActiveTab(tab.key)} style={{
            padding: '0.65rem 1.25rem', border: 'none', fontSize: '0.85rem', fontWeight: 600,
            cursor: 'pointer', display: 'flex', alignItems: 'center', gap: '0.5rem',
            background: activeTab === tab.key ? 'linear-gradient(135deg, var(--accent-primary), var(--violet-700))' : 'var(--bg-secondary)',
            color: activeTab === tab.key ? 'white' : 'var(--text-secondary)',
            transition: 'all 0.2s',
          }}>
            <tab.icon size={15} />
            {tab.label}
            {tab.count !== undefined && tab.count > 0 && (
              <span style={{
                padding: '0.1rem 0.45rem', borderRadius: '100px',
                background: activeTab === tab.key ? 'rgba(255,255,255,0.25)' : tab.accentColor + '22',
                color: activeTab === tab.key ? 'white' : tab.accentColor,
                fontSize: '0.7rem', fontWeight: 700,
              }}>{tab.count}</span>
            )}
          </button>
        ))}
      </div>

      {/* ── Morning Briefing ──────────────────────────────────── */}
      {activeTab === 'briefing' && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: '1.25rem' }}>

          {/* Utilization Health Bar Card */}
          {summary && (
            <div className="card">
              <h3 style={{ fontWeight: 700, marginBottom: '1.25rem', fontSize: '1rem' }}>Workforce Utilization Health</h3>
              <div style={{ display: 'flex', gap: '2.5rem', flexWrap: 'wrap', marginBottom: '1.25rem' }}>
                <div>
                  <p style={{ fontSize: '0.75rem', color: 'var(--text-secondary)', marginBottom: '0.3rem' }}>Overall Utilization</p>
                  <p style={{ fontSize: '1.75rem', fontWeight: 800, color: summary.avg_utilization_pct >= 75 ? 'var(--success)' : '#EF4444' }}>
                    {summary.avg_utilization_pct}%
                  </p>
                </div>
                <div>
                  <p style={{ fontSize: '0.75rem', color: 'var(--text-secondary)', marginBottom: '0.3rem' }}>Billable Utilization</p>
                  <p style={{ fontSize: '1.75rem', fontWeight: 800, color: 'var(--accent-primary)' }}>{summary.avg_billable_utilization_pct}%</p>
                </div>
                <div>
                  <p style={{ fontSize: '0.75rem', color: 'var(--text-secondary)', marginBottom: '0.3rem' }}>Revenue Leakage Gap</p>
                  <p style={{ fontSize: '1.75rem', fontWeight: 800, color: '#EF4444' }}>-{summary.billable_gap_pct}%</p>
                </div>
              </div>
              {/* Health bar */}
              <div style={{ background: 'var(--bg-tertiary)', borderRadius: '100px', height: '12px', overflow: 'hidden', position: 'relative' }}>
                <div style={{ position: 'absolute', top: 0, left: 0, height: '100%', width: `${Math.min(summary.avg_utilization_pct, 100)}%`, background: 'linear-gradient(90deg, var(--violet-400), var(--accent-primary))', borderRadius: '100px', transition: 'width 1.2s ease' }} />
                <div style={{ position: 'absolute', top: 0, left: 0, height: '100%', width: `${Math.min(summary.avg_billable_utilization_pct, 100)}%`, background: 'var(--success)', opacity: 0.55, borderRadius: '100px' }} />
                <div style={{ position: 'absolute', top: 0, left: '75%', width: '2px', height: '100%', background: '#EF4444', opacity: 0.8 }} />
              </div>
              <div style={{ display: 'flex', justifyContent: 'space-between', marginTop: '0.4rem', fontSize: '0.7rem', color: 'var(--text-tertiary)' }}>
                <span>0%</span>
                <span style={{ color: '#EF4444' }}>▲ 75% Target</span>
                <span>100%</span>
              </div>
            </div>
          )}

          {/* Top Action Items */}
          <div className="card">
            <div style={{ display: 'flex', alignItems: 'center', gap: '0.75rem', marginBottom: '1.25rem' }}>
              <div style={{ padding: '0.5rem', background: 'var(--accent-primary-light)', borderRadius: 'var(--radius-md)' }}>
                <Zap size={20} color="var(--accent-primary)" />
              </div>
              <div>
                <h3 style={{ fontWeight: 700, fontSize: '1rem' }}>Top Action Items</h3>
                <p style={{ fontSize: '0.75rem', color: 'var(--text-secondary)' }}>Ranked by impact score (headcount × utilization gap)</p>
              </div>
            </div>

            {loading ? (
              <p style={{ color: 'var(--text-tertiary)', fontSize: '0.875rem' }}>Loading…</p>
            ) : insights.length === 0 ? (
              <div style={{ textAlign: 'center', padding: '2rem', color: 'var(--text-tertiary)' }}>
                <BarChart3 size={32} style={{ marginBottom: '0.5rem', opacity: 0.4 }} />
                <p>No insights yet. Run the pipeline first.</p>
              </div>
            ) : (
              <div style={{ display: 'flex', flexDirection: 'column', gap: '0.75rem' }}>
                {insights.slice(0, 5).map((ins, i) => (
                  <div key={i} style={{
                    padding: '1rem 1.25rem', borderRadius: 'var(--radius-lg)',
                    background: i === 0 ? 'linear-gradient(135deg, rgba(124,58,237,0.06), rgba(139,92,246,0.03))' : 'var(--bg-tertiary)',
                    border: `1px solid ${i === 0 ? 'var(--violet-200)' : 'var(--glass-border)'}`,
                    display: 'flex', gap: '1rem', alignItems: 'flex-start',
                  }}>
                    <div style={{
                      minWidth: '28px', height: '28px', borderRadius: '50%', flexShrink: 0,
                      background: i === 0 ? 'var(--accent-primary)' : 'transparent',
                      border: `2px solid ${i === 0 ? 'var(--accent-primary)' : 'var(--glass-border)'}`,
                      display: 'flex', alignItems: 'center', justifyContent: 'center',
                      fontSize: '0.75rem', fontWeight: 800,
                      color: i === 0 ? 'white' : 'var(--text-secondary)',
                    }}>
                      {i + 1}
                    </div>
                    <div style={{ flex: 1 }}>
                      <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', marginBottom: '0.35rem', flexWrap: 'wrap' }}>
                        <span style={{ padding: '0.15rem 0.6rem', borderRadius: '100px', background: getCategoryColor(ins.category) + '18', color: getCategoryColor(ins.category), fontSize: '0.7rem', fontWeight: 700 }}>
                          {ins.category}
                        </span>
                        {ins.affected_group && (
                          <span style={{ fontSize: '0.75rem', color: 'var(--text-secondary)' }}>{ins.affected_group}</span>
                        )}
                        {ins.affected_headcount > 0 && (
                          <span style={{ fontSize: '0.75rem', color: 'var(--text-tertiary)' }}>· {ins.affected_headcount} people</span>
                        )}
                      </div>
                      <p style={{ fontWeight: 600, fontSize: '0.875rem', marginBottom: '0.35rem', color: 'var(--text-primary)' }}>
                        {ins.description}
                      </p>
                      {ins.recommended_action && (
                        <div style={{ display: 'flex', alignItems: 'flex-start', gap: '0.4rem' }}>
                          <ChevronRight size={14} color="var(--success)" style={{ marginTop: '2px', flexShrink: 0 }} />
                          <p style={{ fontSize: '0.8rem', color: 'var(--text-secondary)' }}>{ins.recommended_action}</p>
                        </div>
                      )}
                    </div>
                    {(ins.utilization_gap_pct || 0) > 0 && (
                      <div style={{ textAlign: 'right', flexShrink: 0 }}>
                        <p style={{ fontSize: '1.1rem', fontWeight: 800, color: '#EF4444' }}>-{(ins.utilization_gap_pct || 0).toFixed(0)}%</p>
                        <p style={{ fontSize: '0.65rem', color: 'var(--text-tertiary)' }}>util gap</p>
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* Quick Stat Cards row */}
          {summary && (
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: '1rem' }}>
              <QuickStatCard title="Deploy Now" value={summary.bench_count} desc="Employees on bench available for immediate placement" color="#F59E0B" icon={UserMinus} onClick={() => setActiveTab('bench')} />
              <QuickStatCard title="Burnout Risk" value={summary.burnout_risk_count} desc="Averaging >100% utilization — attrition risk" color="#EF4444" icon={Flame} onClick={() => setActiveTab('burnout')} />
              <QuickStatCard title="Revenue Leak" value={summary.shadow_bench_count} desc="High total util, low billable — stuck on internal work" color="var(--violet-600)" icon={Eye} onClick={() => setActiveTab('shadow')} />
            </div>
          )}
        </div>
      )}

      {/* ── Deployable Bench ──────────────────────────────────── */}
      {activeTab === 'bench' && (
        <div className="card">
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.75rem', marginBottom: '1rem' }}>
            <UserMinus size={20} color="#F59E0B" />
            <div>
              <h3 style={{ fontWeight: 700, fontSize: '1rem' }}>Deployable Bench Capacity</h3>
              <p style={{ fontSize: '0.75rem', color: 'var(--text-secondary)' }}>
                {benchData.length} employees available for immediate placement — sorted by seniority
              </p>
            </div>
          </div>
          <EmployeeTable data={benchData} accent="#F59E0B" showBillable={false} loading={loading} />
        </div>
      )}

      {/* ── Burnout Watchlist ─────────────────────────────────── */}
      {activeTab === 'burnout' && (
        <div className="card">
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.75rem', marginBottom: '1rem' }}>
            <Flame size={20} color="#EF4444" />
            <div>
              <h3 style={{ fontWeight: 700, fontSize: '1rem' }}>Burnout Watchlist</h3>
              <p style={{ fontSize: '0.75rem', color: 'var(--text-secondary)' }}>
                {burnoutData.length} employees averaging ≥100% utilization — high flight risk
              </p>
            </div>
          </div>
          <EmployeeTable data={burnoutData} accent="#EF4444" showBillable loading={loading} />
        </div>
      )}

      {/* ── Shadow Bench ──────────────────────────────────────── */}
      {activeTab === 'shadow' && (
        <div className="card">
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.75rem', marginBottom: '1rem' }}>
            <Eye size={20} color="var(--violet-600)" />
            <div>
              <h3 style={{ fontWeight: 700, fontSize: '1rem' }}>Shadow Bench — Revenue Leakage</h3>
              <p style={{ fontSize: '0.75rem', color: 'var(--text-secondary)' }}>
                {shadowData.length} employees with ≤30% billable despite ≥50% total utilization — "busy but not profitable"
              </p>
            </div>
          </div>
          <EmployeeTable data={shadowData} accent="var(--violet-600)" showBillable loading={loading} />
        </div>
      )}

      {/* ── AI Forecast Intel ─────────────────────────────────── */}
      {activeTab === 'forecast_llm' && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: '1.25rem' }}>
          <div className="card">
            <div style={{ display: 'flex', alignItems: 'center', gap: '0.75rem', marginBottom: '1.25rem' }}>
              <div style={{ padding: '0.5rem', background: '#DCFCE7', borderRadius: 'var(--radius-md)' }}>
                <Zap size={20} color="var(--success)" />
              </div>
              <div>
                <h3 style={{ fontWeight: 700, fontSize: '1rem' }}>AI-Powered Forecast Intelligence</h3>
                <p style={{ fontSize: '0.75rem', color: 'var(--text-secondary)' }}>
                  Generative AI narratives interpreting numeric trends and capacity risks
                </p>
              </div>
            </div>

            {loading ? (
              <p style={{ color: 'var(--text-tertiary)', fontSize: '0.875rem' }}>Loading…</p>
            ) : forecastNarratives.length === 0 ? (
              <div style={{ textAlign: 'center', padding: '2rem', color: 'var(--text-tertiary)' }}>
                <CheckCircle size={32} style={{ marginBottom: '0.5rem', opacity: 0.4 }} color="var(--success)" />
                <p>No major forecasting risks detected by AI.</p>
              </div>
            ) : (
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(320px, 1fr))', gap: '1rem' }}>
                {forecastNarratives.map((fn, i) => (
                  <div key={i} className="card" style={{ background: 'var(--bg-tertiary)', border: '1px solid var(--glass-border)' }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: '0.75rem' }}>
                      <div>
                        <p style={{ fontSize: '0.7rem', textTransform: 'uppercase', color: 'var(--text-tertiary)', fontWeight: 700, letterSpacing: '0.05em' }}>
                          {fn.dimension}: {fn.dimension_value}
                        </p>
                        <h4 style={{ fontWeight: 700, fontSize: '0.9rem', color: 'var(--text-primary)' }}>{fn.llm_urgency} Risk</h4>
                      </div>
                      <span style={{
                        padding: '0.2rem 0.6rem', borderRadius: '100px',
                        background: fn.risk_category === 'HIGH' ? '#EF4444' : '#F59E0B',
                        color: 'white', fontSize: '0.7rem', fontWeight: 800
                      }}>
                        {fn.projected_utilization_pct}% Util
                      </span>
                    </div>

                    <p style={{ fontSize: '0.875rem', color: 'var(--text-secondary)', lineHeight: 1.5, marginBottom: '1rem', fontStyle: 'italic' }}>
                      "{fn.llm_narrative}"
                    </p>

                    <div style={{ padding: '0.75rem', borderRadius: 'var(--radius-md)', background: '#DCFCE7', borderLeft: '3px solid var(--success)' }}>
                      <p style={{ fontSize: '0.7rem', fontWeight: 700, color: 'var(--success)', textTransform: 'uppercase', marginBottom: '0.25rem' }}>AI Recommendation</p>
                      <p style={{ fontSize: '0.8rem', color: 'var(--text-primary)', fontWeight: 500 }}>{fn.llm_intervention}</p>
                    </div>

                    <div style={{ display: 'flex', justifyContent: 'space-between', marginTop: '1rem', borderTop: '1px solid var(--glass-border)', paddingTop: '0.75rem' }}>
                      <span style={{ fontSize: '0.7rem', color: 'var(--text-tertiary)' }}>Trend: {fn.trend_direction}</span>
                      <span style={{ fontSize: '0.7rem', color: 'var(--text-tertiary)' }}>Target Period: {fn.period}</span>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}

    </div>
  );
}
