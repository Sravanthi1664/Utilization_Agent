"use client";

import React, { useState, useEffect, useCallback } from 'react';
import {
  FileText, AlertTriangle, Search, ChevronLeft, ChevronRight, Shield
} from 'lucide-react';

const API = 'http://localhost:8000';

export default function AuditPage() {
  const [auditData, setAuditData] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [searchTerm, setSearchTerm] = useState('');
  const [severityFilter, setSeverityFilter] = useState('');
  const [page, setPage] = useState(0);
  const pageSize = 30;

  const fetchData = useCallback(async () => {
    setLoading(true);
    try {
      const res = await fetch(`${API}/audit-log?limit=2000`);
      const json = await res.json();
      setAuditData(json.data || []);
    } catch (e) {
      console.error("Failed to fetch audit data", e);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { fetchData(); }, [fetchData]);

  // Filter
  const filtered = auditData.filter(d => {
    if (severityFilter && d.severity !== severityFilter) return false;
    if (searchTerm) {
      const term = searchTerm.toLowerCase();
      return (
        (d.description || '').toLowerCase().includes(term) ||
        (d.event_type || '').toLowerCase().includes(term) ||
        (d.employee_id || '').toLowerCase().includes(term) ||
        (d.rule_id || '').toLowerCase().includes(term)
      );
    }
    return true;
  });

  const totalPages = Math.ceil(filtered.length / pageSize);
  const paged = filtered.slice(page * pageSize, (page + 1) * pageSize);

  // Severity stats
  const errorCount = auditData.filter(d => d.severity === 'ERROR').length;
  const warningCount = auditData.filter(d => d.severity === 'WARNING').length;
  const infoCount = auditData.filter(d => d.severity === 'INFO').length;

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '1.5rem' }}>

      {/* Header */}
      <div>
        <h2 style={{ fontSize: '1.75rem', fontWeight: 700, letterSpacing: '-0.025em', marginBottom: '0.25rem' }}>
          Audit Log
        </h2>
        <p style={{ color: 'var(--text-secondary)', fontSize: '0.875rem' }}>
          Validation rejections, delta alerts, and pipeline events
        </p>
      </div>

      {/* Summary Cards */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: '1rem' }}>
        <KPICard title="Total Events" value={auditData.length} icon={<FileText size={22} />}
          color="var(--accent-primary)" bgColor="var(--accent-primary-light)" />
        <KPICard title="Errors" value={errorCount} icon={<AlertTriangle size={22} />}
          color="var(--danger)" bgColor="var(--danger-bg)" />
        <KPICard title="Warnings" value={warningCount} icon={<Shield size={22} />}
          color="var(--warning)" bgColor="var(--warning-bg)" />
        <KPICard title="Info" value={infoCount} icon={<FileText size={22} />}
          color="var(--success)" bgColor="var(--success-bg)" />
      </div>

      {/* Controls */}
      <div style={{ display: 'flex', gap: '0.75rem', alignItems: 'center', flexWrap: 'wrap' }}>
        <div style={{
          display: 'flex', alignItems: 'center', gap: '0.5rem',
          padding: '0.5rem 0.9rem', borderRadius: 'var(--radius-md)',
          border: '1px solid var(--glass-border)', background: 'var(--bg-secondary)',
          flex: '1', maxWidth: '400px',
        }}>
          <Search size={16} color="var(--text-tertiary)" />
          <input
            value={searchTerm}
            onChange={e => { setSearchTerm(e.target.value); setPage(0); }}
            placeholder="Search events..."
            style={{
              border: 'none', outline: 'none', background: 'transparent',
              color: 'var(--text-primary)', fontSize: '0.85rem', width: '100%',
            }}
          />
        </div>
        <select
          value={severityFilter}
          onChange={e => { setSeverityFilter(e.target.value); setPage(0); }}
          style={selectStyle}
        >
          <option value="">All Severities</option>
          <option value="ERROR">ERROR</option>
          <option value="WARNING">WARNING</option>
          <option value="INFO">INFO</option>
        </select>
        <span style={{ fontSize: '0.8rem', color: 'var(--text-secondary)' }}>
          {filtered.length} records
        </span>
      </div>

      {/* Table */}
      <div className="card">
        <div style={{ overflowX: 'auto' }}>
          <table className="data-table">
            <thead>
              <tr>
                <th>Severity</th>
                <th>Event Type</th>
                <th>Rule</th>
                <th>Employee ID</th>
                <th>Period</th>
                <th>Description</th>
              </tr>
            </thead>
            <tbody>
              {paged.length > 0 ? paged.map((d: any, i: number) => (
                <tr key={i}>
                  <td><SeverityBadge severity={d.severity} /></td>
                  <td style={{ fontWeight: 600, fontSize: '0.85rem' }}>{d.event_type}</td>
                  <td style={{ fontFamily: 'var(--font-geist-mono)', fontSize: '0.8rem' }}>{d.rule_id || '-'}</td>
                  <td style={{ fontSize: '0.8rem' }}>{d.employee_id || '-'}</td>
                  <td style={{ fontSize: '0.8rem' }}>{d.period || '-'}</td>
                  <td style={{ fontSize: '0.8rem', maxWidth: '400px' }}>
                    {String(d.description || '').slice(0, 120)}
                    {String(d.description || '').length > 120 ? '...' : ''}
                  </td>
                </tr>
              )) : (
                <tr><td colSpan={6} style={{ textAlign: 'center', padding: '2rem', color: 'var(--text-tertiary)' }}>
                  {loading ? 'Loading...' : 'No audit records found.'}
                </td></tr>
              )}
            </tbody>
          </table>
        </div>

        {/* Pagination */}
        {totalPages > 1 && (
          <div style={{ display: 'flex', justifyContent: 'center', alignItems: 'center', gap: '0.75rem', marginTop: '1rem' }}>
            <button onClick={() => setPage(p => Math.max(0, p - 1))} disabled={page === 0} style={pageBtn}>
              <ChevronLeft size={16} />
            </button>
            <span style={{ fontSize: '0.85rem', color: 'var(--text-secondary)' }}>
              Page {page + 1} of {totalPages}
            </span>
            <button onClick={() => setPage(p => Math.min(totalPages - 1, p + 1))} disabled={page >= totalPages - 1} style={pageBtn}>
              <ChevronRight size={16} />
            </button>
          </div>
        )}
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

function SeverityBadge({ severity }: { severity: string }) {
  const map: Record<string, string> = {
    ERROR: 'badge-declining',
    WARNING: 'badge-stable',
    INFO: 'badge-improving',
  };
  return <span className={map[severity] || 'badge-stable'}>{severity}</span>;
}

const selectStyle: React.CSSProperties = {
  padding: '0.5rem 0.9rem', borderRadius: 'var(--radius-md)', border: '1px solid var(--glass-border)',
  background: 'var(--bg-secondary)', color: 'var(--text-primary)', fontSize: '0.85rem', fontWeight: 500, cursor: 'pointer',
};

const pageBtn: React.CSSProperties = {
  display: 'flex', alignItems: 'center', justifyContent: 'center',
  width: '32px', height: '32px', borderRadius: 'var(--radius-md)',
  border: '1px solid var(--glass-border)', background: 'var(--bg-secondary)',
  cursor: 'pointer', color: 'var(--text-secondary)',
};
