"use client";

import React, { useState, useEffect, useCallback } from 'react';
import {
  Users, TrendingUp, TrendingDown, Minus, BarChart3,
  ArrowRightLeft, Filter, ChevronDown, ChevronUp, AlertTriangle
} from 'lucide-react';
import {
  BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer,
  Legend, ReferenceLine
} from 'recharts';

const API = 'http://localhost:8000';

export default function ViewsPage() {
  const [summaryData, setSummaryData] = useState<any[]>([]);
  const [trendData, setTrendData] = useState<any[]>([]);
  const [dimension, setDimension] = useState('rm');
  const [periods, setPeriods] = useState<string[]>([]);
  const [selectedPeriod, setSelectedPeriod] = useState('');
  const [loading, setLoading] = useState(true);
  const [sortField, setSortField] = useState('avg_utilization_pct');
  const [sortDir, setSortDir] = useState<'asc' | 'desc'>('desc');
  const [expandedRow, setExpandedRow] = useState<string | null>(null);
  const [drillDownData, setDrillDownData] = useState<any[]>([]);
  const [drillLoading, setDrillLoading] = useState(false);
  const [timeGrain, setTimeGrain] = useState('1m');

  const fetchData = useCallback(async () => {
    setLoading(true);
    try {
      const periodParam = selectedPeriod ? `&period=${selectedPeriod}` : '';
      const [summaryRes, trendRes, periodsRes] = await Promise.all([
        fetch(`${API}/utilization/summary?dimension=${dimension}${periodParam}&time_grain=${timeGrain}`),
        fetch(`${API}/utilization/trend?dimension=${dimension}`),
        fetch(`${API}/utilization/periods`),
      ]);
      const summaryJson = await summaryRes.json();
      const trendJson = await trendRes.json();
      const periodsJson = await periodsRes.json();
      setSummaryData(summaryJson.data || []);
      setTrendData(trendJson.data || []);
      setPeriods(periodsJson.periods || []);
      setExpandedRow(null);
    } catch (e) {
      console.error("Failed to fetch data", e);
    } finally {
      setLoading(false);
    }
  }, [dimension, selectedPeriod, timeGrain]);

  useEffect(() => { fetchData(); }, [fetchData]);

  // Employee drill-down
  const handleRowClick = async (dimensionValue: string) => {
    if (expandedRow === dimensionValue) {
      setExpandedRow(null);
      return;
    }
    setExpandedRow(dimensionValue);
    setDrillLoading(true);
    try {
      const param = dimension === 'rm' ? `rm=${encodeURIComponent(dimensionValue)}`
        : dimension === 'ssl' ? `ssl=${encodeURIComponent(dimensionValue)}`
        : '';
      const periodParam = selectedPeriod ? `&period=${selectedPeriod}` : '';
      const res = await fetch(`${API}/utilization/employees?${param}${periodParam}&limit=50`);
      const json = await res.json();
      setDrillDownData(json.data || []);
    } catch (e) {
      console.error("Drill-down failed", e);
    } finally {
      setDrillLoading(false);
    }
  };

  // Merge trend direction
  const enrichedData = summaryData.map(d => {
    const trend = trendData.find(t => t.dimension_value === d.dimension_value);
    return { ...d, trend_direction: trend?.trend_direction || 'Stable' };
  });

  // Sort
  const sorted = [...enrichedData].sort((a, b) => {
    const av = a[sortField] ?? 0;
    const bv = b[sortField] ?? 0;
    return sortDir === 'desc' ? bv - av : av - bv;
  });

  const handleSort = (field: string) => {
    if (sortField === field) setSortDir(prev => prev === 'desc' ? 'asc' : 'desc');
    else { setSortField(field); setSortDir('desc'); }
  };

  const chartData = sorted.slice(0, 20).map(d => ({
    name: String(d.dimension_value || '').length > 15
      ? String(d.dimension_value).slice(0, 15) + '...'
      : String(d.dimension_value || 'N/A'),
    'Avg Utilization': d.avg_utilization_pct || 0,
    'Headcount': d.headcount || 0,
    'Bench': d.bench_count || 0,
  }));

  const dims = [
    { key: 'rm', label: 'By RM', icon: Users },
    { key: 'ssl', label: 'By SSL', icon: ArrowRightLeft },
    { key: 'location', label: 'By Location', icon: Filter },
    { key: 'grade', label: 'By Grade', icon: BarChart3 },
  ];

  // KPIs for this dimension
  const totalGroups = sorted.length;
  const avgUtil = totalGroups > 0 ? sorted.reduce((s, d) => s + (d.avg_utilization_pct || 0), 0) / totalGroups : 0;
  const criticalGroups = sorted.filter(d => (d.avg_utilization_pct || 0) < 50 && (d.avg_utilization_pct || 0) > 0).length;

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '1.5rem' }}>

      {/* Header */}
      <div>
        <h2 style={{ fontSize: '1.75rem', fontWeight: 700, letterSpacing: '-0.025em', marginBottom: '0.25rem' }}>
          RM / SSL / Location Views
        </h2>
        <p style={{ color: 'var(--text-secondary)', fontSize: '0.875rem' }}>
          Click any row to drill down into individual employees
        </p>
      </div>

      {/* Dimension Tabs */}
      <div style={{ display: 'flex', gap: '0', borderRadius: 'var(--radius-lg)', overflow: 'hidden', border: '1px solid var(--glass-border)', width: 'fit-content' }}>
        {dims.map(d => (
          <button key={d.key} onClick={() => setDimension(d.key)} style={{
            padding: '0.65rem 1.25rem', border: 'none', fontSize: '0.85rem', fontWeight: 600,
            cursor: 'pointer', display: 'flex', alignItems: 'center', gap: '0.5rem',
            background: dimension === d.key
              ? 'linear-gradient(135deg, var(--accent-primary), var(--violet-700))'
              : 'var(--bg-secondary)',
            color: dimension === d.key ? 'white' : 'var(--text-secondary)',
            transition: 'all 0.2s',
          }}>
            <d.icon size={16} /> {d.label}
          </button>
        ))}
      </div>

      {/* Controls + KPI mini */}
      <div style={{ display: 'flex', gap: '1rem', alignItems: 'center', flexWrap: 'wrap' }}>
        <select value={selectedPeriod} onChange={e => setSelectedPeriod(e.target.value)} style={selectStyle}>
          <option value="">All Periods</option>
          {periods.map(p => <option key={p} value={p}>{p}</option>)}
        </select>
        <select value={timeGrain} onChange={e => setTimeGrain(e.target.value)} style={selectStyle}>
          <option value="1m">1 Month</option>
          <option value="2m">2 Months</option>
          <option value="quarter">Quarterly</option>
        </select>
        <div style={{ display: 'flex', gap: '1.5rem', marginLeft: 'auto', fontSize: '0.85rem' }}>
          <span style={{ color: 'var(--text-secondary)' }}>
            <strong style={{ color: 'var(--accent-primary)' }}>{totalGroups}</strong> groups
          </span>
          <span style={{ color: 'var(--text-secondary)' }}>
            Avg <strong style={{ color: avgUtil >= 75 ? 'var(--success)' : 'var(--danger)' }}>{avgUtil.toFixed(0)}%</strong>
          </span>
          {criticalGroups > 0 && (
            <span style={{ color: 'var(--danger)' }}>
              <AlertTriangle size={14} style={{ verticalAlign: 'middle' }} /> <strong>{criticalGroups}</strong> critical (&lt;50%)
            </span>
          )}
        </div>
      </div>

      {/* Chart */}
      <div className="card">
        <h3 style={{ fontSize: '1rem', fontWeight: 600, marginBottom: '1.25rem' }}>
          Utilization by {dimension.toUpperCase()}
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
                <Bar dataKey="Avg Utilization" fill="var(--accent-primary)" radius={[6, 6, 0, 0]} />
                <Bar dataKey="Headcount" fill="var(--violet-300)" radius={[6, 6, 0, 0]} />
                <Bar dataKey="Bench" fill="var(--warning)" radius={[6, 6, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          ) : <EmptyState loading={loading} />}
        </div>
      </div>

      {/* Sortable Table with Drill-Down */}
      <div className="card">
        <h3 style={{ fontSize: '1rem', fontWeight: 600, marginBottom: '1rem' }}>
          {dimension.toUpperCase()} Breakdown — Click to drill down
        </h3>
        <div style={{ overflowX: 'auto' }}>
          <table className="data-table">
            <thead>
              <tr>
                <th style={{ width: '30px' }}></th>
                <th>{dimension.toUpperCase()}</th>
                <th onClick={() => handleSort('headcount')} style={thSort}>
                  HC {sortField === 'headcount' && (sortDir === 'desc' ? '↓' : '↑')}
                </th>
                <th onClick={() => handleSort('avg_utilization_pct')} style={thSort}>
                  Util % {sortField === 'avg_utilization_pct' && (sortDir === 'desc' ? '↓' : '↑')}
                </th>
                <th onClick={() => handleSort('avg_billable_utilization_pct')} style={thSort}>
                  Billable % {sortField === 'avg_billable_utilization_pct' && (sortDir === 'desc' ? '↓' : '↑')}
                </th>
                <th onClick={() => handleSort('bench_count')} style={thSort}>
                  Bench {sortField === 'bench_count' && (sortDir === 'desc' ? '↓' : '↑')}
                </th>
                <th onClick={() => handleSort('low_util_count')} style={thSort}>
                  Flagged {sortField === 'low_util_count' && (sortDir === 'desc' ? '↓' : '↑')}
                </th>
                <th>Trend</th>
              </tr>
            </thead>
            <tbody>
              {sorted.length > 0 ? sorted.map((d: any, i: number) => {
                const dimVal = d.dimension_value || 'N/A';
                const isExpanded = expandedRow === dimVal;
                const canDrill = dimension === 'rm' || dimension === 'ssl';
                return (
                  <React.Fragment key={i}>
                    <tr
                      className={d.avg_utilization_pct < 75 ? 'flag-low-util' : 'flag-ok'}
                      onClick={() => canDrill && handleRowClick(dimVal)}
                      style={{ cursor: canDrill ? 'pointer' : 'default' }}
                    >
                      <td>
                        {canDrill && (isExpanded
                          ? <ChevronUp size={14} color="var(--text-tertiary)" />
                          : <ChevronDown size={14} color="var(--text-tertiary)" />)}
                      </td>
                      <td style={{ fontWeight: 600 }}>{dimVal}</td>
                      <td>{d.headcount || 0}</td>
                      <td>
                        <span style={{ fontWeight: 600, color: (d.avg_utilization_pct || 0) >= 75 ? 'var(--success)' : 'var(--danger)' }}>
                          {(d.avg_utilization_pct || 0).toFixed(1)}%
                        </span>
                      </td>
                      <td>{(d.avg_billable_utilization_pct || 0).toFixed(1)}%</td>
                      <td>{d.bench_count || 0}</td>
                      <td style={{ color: (d.low_util_count || 0) > 0 ? 'var(--danger)' : 'var(--text-secondary)' }}>
                        {d.low_util_count || 0}
                      </td>
                      <td><TrendBadge direction={d.trend_direction} /></td>
                    </tr>

                    {/* Employee Drill-Down */}
                    {isExpanded && (
                      <tr>
                        <td colSpan={8} style={{ padding: 0, background: 'var(--bg-tertiary)' }}>
                          <div style={{ padding: '1rem 1.5rem' }}>
                            <p style={{ fontWeight: 600, fontSize: '0.85rem', marginBottom: '0.75rem', color: 'var(--accent-primary)' }}>
                              Employees under {dimVal}
                            </p>
                            {drillLoading ? (
                              <p style={{ color: 'var(--text-tertiary)', fontSize: '0.85rem' }}>Loading...</p>
                            ) : drillDownData.length > 0 ? (
                              <div style={{ overflowX: 'auto', maxHeight: '300px', overflowY: 'auto' }}>
                                <table className="data-table" style={{ fontSize: '0.8rem' }}>
                                  <thead>
                                    <tr>
                                      <th>Employee</th>
                                      <th>Grade</th>
                                      <th>Project</th>
                                      <th>Util %</th>
                                      <th>Billable %</th>
                                      <th>Bench</th>
                                      <th>Allocation</th>
                                    </tr>
                                  </thead>
                                  <tbody>
                                    {drillDownData.map((emp: any, j: number) => (
                                      <tr key={j}>
                                        <td style={{ fontWeight: 500 }}>
                                          {emp.employee_name || emp.employee_id || 'N/A'}
                                        </td>
                                        <td>{emp.grade || '-'}</td>
                                        <td>{String(emp.project_name || '-').slice(0, 25)}</td>
                                        <td>
                                          <span style={{
                                            fontWeight: 600,
                                            color: (emp.utilization_pct || 0) >= 75 ? 'var(--success)' : 'var(--danger)',
                                          }}>
                                            {(emp.utilization_pct || 0).toFixed(1)}%
                                          </span>
                                        </td>
                                        <td>{(emp.billable_utilization_pct || 0).toFixed(1)}%</td>
                                        <td>
                                          {emp.bench_flag ? (
                                            <span className="badge-declining">Bench</span>
                                          ) : (
                                            <span style={{ color: 'var(--text-tertiary)' }}>—</span>
                                          )}
                                        </td>
                                        <td>{emp.allocation_pct != null ? `${emp.allocation_pct}%` : '-'}</td>
                                      </tr>
                                    ))}
                                  </tbody>
                                </table>
                              </div>
                            ) : (
                              <p style={{ color: 'var(--text-tertiary)', fontSize: '0.85rem' }}>No employee records found</p>
                            )}
                          </div>
                        </td>
                      </tr>
                    )}
                  </React.Fragment>
                );
              }) : (
                <tr><td colSpan={8} style={{ textAlign: 'center', padding: '2rem', color: 'var(--text-tertiary)' }}>
                  {loading ? 'Loading...' : 'No data. Run the pipeline.'}
                </td></tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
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
        {loading ? 'Loading...' : 'No data available.'}
      </p>
    </div>
  );
}

const selectStyle: React.CSSProperties = {
  padding: '0.5rem 0.9rem', borderRadius: 'var(--radius-md)', border: '1px solid var(--glass-border)',
  background: 'var(--bg-secondary)', color: 'var(--text-primary)', fontSize: '0.85rem', fontWeight: 500, cursor: 'pointer',
};
const thSort: React.CSSProperties = { cursor: 'pointer', userSelect: 'none' };
const tooltipStyle = { background: 'var(--bg-secondary)', border: '1px solid var(--glass-border)', borderRadius: 'var(--radius-md)', fontSize: '0.8rem' };
