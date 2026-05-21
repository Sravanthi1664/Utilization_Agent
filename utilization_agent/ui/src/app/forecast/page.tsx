"use client";

import React, { useState, useEffect, useCallback } from 'react';
import {
  TrendingUp, AlertTriangle, BarChart3, Shield, Clock,
  Target, Zap, Users
} from 'lucide-react';
import {
  LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer,
  Legend, ReferenceLine, BarChart, Bar, Area, AreaChart, ScatterChart,
  Scatter, ZAxis, Cell
} from 'recharts';

const API = 'http://localhost:8000';

export default function ForecastPage() {
  const [forecastData, setForecastData] = useState<any[]>([]);
  const [riskData, setRiskData] = useState<any[]>([]);
  const [rolloffData, setRolloffData] = useState<any[]>([]);
  const [timeseriesData, setTimeseriesData] = useState<any[]>([]);
  const [dimension, setDimension] = useState('overall');
  const [loading, setLoading] = useState(true);
  const [riskFilter, setRiskFilter] = useState('');

  const fetchData = useCallback(async () => {
    setLoading(true);
    try {
      const riskParam = riskFilter ? `?risk_category=${riskFilter}` : '';
      const [forecastRes, riskRes, rolloffRes, tsRes] = await Promise.all([
        fetch(`${API}/forecast?dimension=${dimension}`),
        fetch(`${API}/forecast/risk${riskParam}`),
        fetch(`${API}/forecast/rolloff`),
        fetch(`${API}/utilization/timeseries`),
      ]);
      setForecastData((await forecastRes.json()).data || []);
      setRiskData((await riskRes.json()).data || []);
      setRolloffData((await rolloffRes.json()).data || []);
      setTimeseriesData((await tsRes.json()).data || []);
    } catch (e) {
      console.error("Failed to fetch forecast data", e);
    } finally {
      setLoading(false);
    }
  }, [dimension, riskFilter]);

  useEffect(() => { fetchData(); }, [fetchData]);

  // KPIs
  const highRiskCount = riskData.filter(d => d.risk_category === 'HIGH').length;
  const mediumRiskCount = riskData.filter(d => d.risk_category === 'MEDIUM').length;
  const avgProjectedUtil = forecastData.length > 0
    ? forecastData.reduce((s, d) => s + (d.projected_utilization_pct || 0), 0) / forecastData.length
    : 0;
  const rolloffCount = rolloffData.length;

  // Historical + Projected overlay chart
  const periodGroups: Record<string, any> = {};
  forecastData.forEach(d => {
    const p = d.period;
    if (!periodGroups[p]) periodGroups[p] = { projected_total: 0, count: 0 };
    periodGroups[p].projected_total += d.projected_utilization_pct || 0;
    periodGroups[p].count += 1;
  });

  const overlayData = [
    ...timeseriesData.map(d => ({
      period: d.period,
      'Historical Util %': d.avg_utilization_pct,
      'Projected Util %': null as number | null,
      type: 'historical',
    })),
    ...Object.entries(periodGroups).map(([period, v]: [string, any]) => ({
      period,
      'Historical Util %': null as number | null,
      'Projected Util %': v.count > 0 ? +(v.projected_total / v.count).toFixed(1) : 0,
      type: 'projected',
    })),
  ].sort((a, b) => a.period.localeCompare(b.period));

  // Bridge gap: last historical → first projected
  if (timeseriesData.length > 0 && Object.keys(periodGroups).length > 0) {
    const lastHistorical = timeseriesData[timeseriesData.length - 1];
    const firstProjectedIdx = overlayData.findIndex(d => d.type === 'projected');
    if (firstProjectedIdx > 0) {
      overlayData[firstProjectedIdx - 1] = {
        ...overlayData[firstProjectedIdx - 1],
        'Projected Util %': lastHistorical.avg_utilization_pct,
      };
    }
  }

  // Risk quadrant data — scatter plot
  const quadrantData = riskData
    .filter(d => d.projected_utilization_pct != null && d.confidence_score != null)
    .map(d => ({
      name: String(d.dimension_value || '').slice(0, 20),
      util: d.projected_utilization_pct || 0,
      confidence: (d.confidence_score || 0) * 100,
      risk: d.risk_category,
      color: d.risk_category === 'HIGH' ? '#EF4444' : d.risk_category === 'MEDIUM' ? '#F59E0B' : '#22C55E',
    }));

  // Roll-off timeline grouped by period
  const rolloffByPeriod: Record<string, any[]> = {};
  rolloffData.forEach(d => {
    const p = d.period || 'Unknown';
    if (!rolloffByPeriod[p]) rolloffByPeriod[p] = [];
    rolloffByPeriod[p].push(d);
  });

  // Action summary
  const redeployNeeded = riskData.filter(d => d.risk_category === 'HIGH' && (d.projected_utilization_pct || 0) < 50).length;
  const criticalRolloffs = rolloffData.filter(d => (d.dimension_value || '').includes('30')).length;

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '1.5rem' }}>

      {/* Header */}
      <div>
        <h2 style={{ fontSize: '1.75rem', fontWeight: 700, letterSpacing: '-0.025em', marginBottom: '0.25rem' }}>
          Forecast View
        </h2>
      </div>

      {/* Action Summary Banner */}
      {(redeployNeeded > 0 || criticalRolloffs > 0) && (
        <div style={{
          padding: '1rem 1.5rem', borderRadius: 'var(--radius-xl)',
          background: 'linear-gradient(135deg, #FEF3C7, #FFFBEB)',
          border: '1px solid var(--warning-border)',
          display: 'flex', alignItems: 'center', gap: '1rem',
        }}>
          <Zap size={20} color="var(--warning)" />
          <div>
            <p style={{ fontWeight: 700, fontSize: '0.9rem', color: 'var(--warning)', marginBottom: '0.25rem' }}>
              Action Required
            </p>
            <p style={{ fontSize: '0.85rem', color: 'var(--text-primary)' }}>
              {highRiskCount > 0 && <><strong>{highRiskCount}</strong> groups at HIGH risk of underutilization. </>}
              {rolloffCount > 0 && <><strong>{rolloffCount}</strong> groups have upcoming roll-offs. </>}
              {redeployNeeded > 0 && <>Consider redeployment for <strong>{redeployNeeded}</strong> critically underutilized groups.</>}
            </p>
          </div>
        </div>
      )}

      {/* KPIs */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: '1rem' }}>
        <KPICard title="Avg Projected Util" value={`${avgProjectedUtil.toFixed(1)}%`}
          icon={<TrendingUp size={22} />}
          color={avgProjectedUtil >= 75 ? 'var(--success)' : 'var(--danger)'}
          bgColor={avgProjectedUtil >= 75 ? 'var(--success-bg)' : 'var(--danger-bg)'} />
        <KPICard title="HIGH Risk Groups" value={highRiskCount}
          icon={<Shield size={22} />} color="var(--danger)" bgColor="var(--danger-bg)" />
        <KPICard title="MEDIUM Risk Groups" value={mediumRiskCount}
          icon={<AlertTriangle size={22} />} color="var(--warning)" bgColor="var(--warning-bg)" />
        <KPICard title="Roll-off Alerts" value={rolloffCount}
          icon={<Clock size={22} />} color="var(--accent-primary)" bgColor="var(--accent-primary-light)" />
      </div>

      {/* Controls */}
      <div style={{ display: 'flex', gap: '0.75rem', alignItems: 'center' }}>
        <select value={dimension} onChange={e => setDimension(e.target.value)} style={selectStyle}>
          <option value="overall">Overall</option>
          <option value="rm">By RM</option>
          <option value="ssl">By SSL</option>
          <option value="project">By Project</option>
        </select>
        <select value={riskFilter} onChange={e => setRiskFilter(e.target.value)} style={selectStyle}>
          <option value="">All Risk Levels</option>
          <option value="HIGH">HIGH</option>
          <option value="MEDIUM">MEDIUM</option>
          <option value="LOW">LOW</option>
        </select>
      </div>

      {/* Historical + Projected Overlay Chart */}
      <div className="card">
        <h3 style={{ fontSize: '1rem', fontWeight: 600, marginBottom: '0.35rem' }}>
          Historical vs Projected Utilization
        </h3>
        <p style={{ fontSize: '0.8rem', color: 'var(--text-secondary)', marginBottom: '1rem' }}>
          Solid line = actual historical data. Dashed line = projected forecast.
        </p>
        <div style={{ height: '320px' }}>
          {overlayData.length > 0 ? (
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={overlayData} margin={{ top: 5, right: 20, left: 0, bottom: 5 }}>
                <defs>
                  <linearGradient id="gradHist" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#8B5CF6" stopOpacity={0.3} />
                    <stop offset="95%" stopColor="#8B5CF6" stopOpacity={0} />
                  </linearGradient>
                  <linearGradient id="gradProj" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#22C55E" stopOpacity={0.2} />
                    <stop offset="95%" stopColor="#22C55E" stopOpacity={0} />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 3" stroke="var(--glass-border)" />
                <XAxis dataKey="period" stroke="var(--text-secondary)" fontSize={12} />
                <YAxis stroke="var(--text-secondary)" fontSize={12} domain={[0, 100]} />
                <Tooltip contentStyle={tooltipStyle} />
                <Legend wrapperStyle={{ fontSize: '0.8rem' }} />
                <ReferenceLine y={75} stroke="var(--danger)" strokeDasharray="6 4" strokeWidth={2}
                  label={{ value: '75%', position: 'right', fill: 'var(--danger)', fontSize: 11 }} />
                <Area type="monotone" dataKey="Historical Util %" stroke="#8B5CF6" strokeWidth={3}
                  fill="url(#gradHist)" connectNulls={false}
                  dot={{ r: 4, fill: '#8B5CF6', stroke: 'white', strokeWidth: 2 }} />
                <Area type="monotone" dataKey="Projected Util %" stroke="#22C55E" strokeWidth={3}
                  strokeDasharray="8 4" fill="url(#gradProj)" connectNulls={false}
                  dot={{ r: 4, fill: '#22C55E', stroke: 'white', strokeWidth: 2 }} />
              </AreaChart>
            </ResponsiveContainer>
          ) : <EmptyState loading={loading} />}
        </div>
      </div>

      {/* Risk Matrix + Roll-off Timeline */}
      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '1rem' }}>
        {/* Risk Quadrant */}
        <div className="card">
          <h3 style={{ fontSize: '1rem', fontWeight: 600, marginBottom: '0.35rem' }}>
            Risk Matrix
          </h3>
          <p style={{ fontSize: '0.8rem', color: 'var(--text-secondary)', marginBottom: '1rem' }}>
            X = Projected Utilization, Y = Confidence. Bottom-left = highest risk.
          </p>
          <div style={{ height: '280px' }}>
            {quadrantData.length > 0 ? (
              <ResponsiveContainer width="100%" height="100%">
                <ScatterChart margin={{ top: 10, right: 20, left: 0, bottom: 10 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="var(--glass-border)" />
                  <XAxis dataKey="util" name="Projected Util %" stroke="var(--text-secondary)" fontSize={11}
                    domain={[0, 100]} label={{ value: 'Projected Util %', position: 'bottom', offset: 0, fontSize: 11 }} />
                  <YAxis dataKey="confidence" name="Confidence %" stroke="var(--text-secondary)" fontSize={11}
                    domain={[0, 100]} label={{ value: 'Confidence %', angle: -90, position: 'insideLeft', fontSize: 11 }} />
                  <ZAxis range={[60, 200]} />
                  <Tooltip contentStyle={tooltipStyle} cursor={{ strokeDasharray: '3 3' }}
                    formatter={(val: any, name: string) => [`${val}%`, name]} />
                  <ReferenceLine x={75} stroke="var(--danger)" strokeDasharray="4 4" />
                  <ReferenceLine y={50} stroke="var(--warning)" strokeDasharray="4 4" />
                  <Scatter data={quadrantData}>
                    {quadrantData.map((entry, i) => <Cell key={i} fill={entry.color} />)}
                  </Scatter>
                </ScatterChart>
              </ResponsiveContainer>
            ) : <EmptyState loading={loading} />}
          </div>
          <div style={{ display: 'flex', justifyContent: 'center', gap: '1rem', marginTop: '0.5rem', fontSize: '0.75rem' }}>
            <span style={{ display: 'flex', alignItems: 'center', gap: '0.3rem' }}>
              <span style={{ width: 8, height: 8, borderRadius: '50%', background: '#EF4444', display: 'inline-block' }} /> HIGH
            </span>
            <span style={{ display: 'flex', alignItems: 'center', gap: '0.3rem' }}>
              <span style={{ width: 8, height: 8, borderRadius: '50%', background: '#F59E0B', display: 'inline-block' }} /> MEDIUM
            </span>
            <span style={{ display: 'flex', alignItems: 'center', gap: '0.3rem' }}>
              <span style={{ width: 8, height: 8, borderRadius: '50%', background: '#22C55E', display: 'inline-block' }} /> LOW
            </span>
          </div>
        </div>

        {/* Roll-off Timeline */}
        <div className="card">
          <h3 style={{ fontSize: '1rem', fontWeight: 600, marginBottom: '0.35rem' }}>
            Roll-off Timeline
          </h3>
          <p style={{ fontSize: '0.8rem', color: 'var(--text-secondary)', marginBottom: '1rem' }}>
            Groups with upcoming roll-offs by period
          </p>
          <div style={{ maxHeight: '320px', overflowY: 'auto', display: 'flex', flexDirection: 'column', gap: '1rem' }}>
            {Object.keys(rolloffByPeriod).length > 0 ? (
              Object.entries(rolloffByPeriod).sort(([a], [b]) => a.localeCompare(b)).map(([period, items]) => (
                <div key={period}>
                  <div style={{
                    display: 'flex', alignItems: 'center', gap: '0.5rem', marginBottom: '0.5rem',
                    padding: '0.35rem 0.75rem', background: 'var(--bg-tertiary)', borderRadius: 'var(--radius-md)',
                  }}>
                    <Clock size={14} color="var(--accent-primary)" />
                    <span style={{ fontWeight: 600, fontSize: '0.85rem' }}>{period}</span>
                    <span className="badge-declining" style={{ marginLeft: 'auto' }}>{items.length} groups</span>
                  </div>
                  {items.slice(0, 5).map((d, j) => (
                    <div key={j} style={{
                      padding: '0.4rem 0.75rem', marginLeft: '1.25rem',
                      borderLeft: '2px solid var(--danger-border)', fontSize: '0.8rem',
                      display: 'flex', justifyContent: 'space-between',
                    }}>
                      <span>{String(d.dimension_value || '').slice(0, 25)}</span>
                      <span style={{ color: 'var(--danger)', fontWeight: 600 }}>
                        {(d.projected_utilization_pct || 0).toFixed(0)}%
                      </span>
                    </div>
                  ))}
                </div>
              ))
            ) : (
              <p style={{ textAlign: 'center', color: 'var(--text-tertiary)', fontSize: '0.85rem', padding: '2rem' }}>
                No roll-offs detected
              </p>
            )}
          </div>
        </div>
      </div>

      {/* Risk Table */}
      <div className="card">
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1rem' }}>
          <h3 style={{ fontSize: '1rem', fontWeight: 600 }}>Risk Assessment Detail</h3>
          <span style={{ fontSize: '0.8rem', color: 'var(--text-secondary)' }}>{riskData.length} records</span>
        </div>
        <div style={{ overflowX: 'auto', maxHeight: '400px', overflowY: 'auto' }}>
          <table className="data-table">
            <thead>
              <tr>
                <th>Dimension</th>
                <th>Value</th>
                <th>Period</th>
                <th>Projected %</th>
                <th>Risk</th>
                <th>Confidence</th>
                <th>Trend</th>
              </tr>
            </thead>
            <tbody>
              {riskData.length > 0 ? riskData.slice(0, 50).map((d: any, i: number) => (
                <tr key={i}>
                  <td style={{ fontSize: '0.8rem' }}>{d.dimension}</td>
                  <td style={{ fontWeight: 600, fontSize: '0.85rem' }}>{String(d.dimension_value || '').slice(0, 25)}</td>
                  <td>{d.period}</td>
                  <td>
                    <span style={{ fontWeight: 600, color: (d.projected_utilization_pct || 0) >= 75 ? 'var(--success)' : 'var(--danger)' }}>
                      {(d.projected_utilization_pct || 0).toFixed(1)}%
                    </span>
                  </td>
                  <td><RiskBadge category={d.risk_category} /></td>
                  <td><ConfidenceDot score={d.confidence_score} label={d.confidence_label} /></td>
                  <td style={{ fontSize: '0.8rem' }}>{d.trend_direction || '-'}</td>
                </tr>
              )) : (
                <tr><td colSpan={7} style={{ textAlign: 'center', padding: '2rem', color: 'var(--text-tertiary)' }}>
                  {loading ? 'Loading...' : 'No risk data.'}
                </td></tr>
              )}
            </tbody>
          </table>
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

function RiskBadge({ category }: { category: string }) {
  const styles: Record<string, { bg: string; color: string; border: string }> = {
    HIGH: { bg: 'var(--danger-bg)', color: 'var(--danger)', border: 'var(--danger-border)' },
    MEDIUM: { bg: 'var(--warning-bg)', color: 'var(--warning)', border: 'var(--warning-border)' },
    LOW: { bg: 'var(--success-bg)', color: 'var(--success)', border: 'var(--success-border)' },
  };
  const s = styles[category] || { bg: 'var(--bg-tertiary)', color: 'var(--text-secondary)', border: 'var(--glass-border)' };
  return <span style={{ display: 'inline-flex', padding: '0.2rem 0.6rem', fontSize: '0.75rem', fontWeight: 600, borderRadius: '100px', backgroundColor: s.bg, color: s.color, border: `1px solid ${s.border}` }}>{category || 'N/A'}</span>;
}

function ConfidenceDot({ score, label }: { score: number; label: string }) {
  const color = score >= 0.8 ? 'var(--success)' : score >= 0.5 ? 'var(--warning)' : 'var(--danger)';
  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: '0.35rem', fontSize: '0.8rem' }}>
      <span style={{ width: 8, height: 8, borderRadius: '50%', background: color, display: 'inline-block' }} />
      {label || 'N/A'}
    </div>
  );
}

function EmptyState({ loading }: { loading: boolean }) {
  return (
    <div style={{ display: 'flex', height: '100%', alignItems: 'center', justifyContent: 'center', flexDirection: 'column', gap: '0.5rem' }}>
      <BarChart3 size={32} color="var(--text-tertiary)" />
      <p style={{ color: 'var(--text-tertiary)', fontSize: '0.85rem' }}>{loading ? 'Loading...' : 'No forecast data.'}</p>
    </div>
  );
}

const selectStyle: React.CSSProperties = { padding: '0.5rem 0.9rem', borderRadius: 'var(--radius-md)', border: '1px solid var(--glass-border)', background: 'var(--bg-secondary)', color: 'var(--text-primary)', fontSize: '0.85rem', fontWeight: 500, cursor: 'pointer' };
const tooltipStyle = { background: 'var(--bg-secondary)', border: '1px solid var(--glass-border)', borderRadius: 'var(--radius-md)', fontSize: '0.8rem' };
