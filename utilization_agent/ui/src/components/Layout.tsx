"use client";

import React, { useState, useEffect } from 'react';
import Sidebar from './Sidebar';
import { ShieldCheck, Clock } from 'lucide-react';

export default function Layout({ children }: { children: React.ReactNode }) {
  const [time, setTime] = useState<Date | null>(null);

  useEffect(() => {
    setTime(new Date());
    const t = setInterval(() => setTime(new Date()), 1000);
    return () => clearInterval(t);
  }, []);

  return (
    <div style={{ display: 'flex', minHeight: '100vh', backgroundColor: 'transparent' }}>
      {/* Dynamic Ambient Background */}
      <div className="ambient-bg">
        <div className="ambient-orb-1" />
        <div className="ambient-orb-2" />
        <div className="ambient-orb-3" />
        <div className="ambient-dot-pattern" />
      </div>

      <Sidebar />
      
      <div style={{ flex: 1, marginLeft: '260px', display: 'flex', flexDirection: 'column' }}>
        <header className="header-premium" style={{ 
          display: 'flex', justifyContent: 'space-between', alignItems: 'center',
          padding: '1rem 2rem', background: 'rgba(255, 255, 255, 0.7)',
          backdropFilter: 'blur(20px)', WebkitBackdropFilter: 'blur(20px)',
          borderBottom: '1px solid var(--glass-border)',
          position: 'sticky', top: 0, zIndex: 10
        }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.75rem' }}>
            <div style={{ width: '8px', height: '8px', borderRadius: '50%', background: 'var(--success)', boxShadow: '0 0 10px var(--success)' }} />
            <span style={{ fontWeight: 700, fontSize: '1.1rem', letterSpacing: '-0.02em', background: 'linear-gradient(90deg, var(--accent-primary), var(--violet-800))', WebkitBackgroundClip: 'text', WebkitTextFillColor: 'transparent' }}>
              Agent 10 | Enterprise Core
            </span>
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: '1.5rem', color: 'var(--text-secondary)', fontSize: '0.85rem', fontWeight: 500 }}>
            <span style={{ display: 'flex', alignItems: 'center', gap: '0.4rem', color: 'var(--success)' }}>
              <ShieldCheck size={16} /> Audit Verified
            </span>
            <span style={{ display: 'flex', alignItems: 'center', gap: '0.4rem' }}>
              <Clock size={16} /> {time ? time.toLocaleTimeString() : ''}
            </span>
          </div>
        </header>
        
        <main style={{ padding: '2rem 2.5rem', flex: 1, position: 'relative' }}>
          {children}
        </main>
      </div>
    </div>
  );
}
