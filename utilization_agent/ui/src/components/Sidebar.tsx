"use client";

import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { 
  LayoutDashboard, Users, FolderKanban, TrendingUp, 
  Lightbulb, FileText, Activity 
} from 'lucide-react';

const NAV_ITEMS = [
  { href: '/',         icon: LayoutDashboard, label: 'Historical Overview' },
  { href: '/views',    icon: Users,           label: 'RM / SSL / Location' },
  { href: '/projects', icon: FolderKanban,    label: 'Project Utilization' },
  { href: '/forecast', icon: TrendingUp,      label: 'Forecast View' },
  { href: '/insights', icon: Lightbulb,       label: 'Executive Insights' },
  { href: '/audit',    icon: FileText,        label: 'Audit Log' },
];

export default function Sidebar() {
  const pathname = usePathname();

  return (
    <aside style={{
      width: '260px',
      backgroundColor: 'var(--bg-sidebar)',
      display: 'flex',
      flexDirection: 'column',
      height: '100vh',
      padding: '1.5rem 1rem',
      position: 'fixed',
      left: 0,
      top: 0,
      zIndex: 50,
      borderRight: '1px solid rgba(255,255,255,0.06)'
    }}>
      {/* Logo */}
      <div style={{ marginBottom: '2.5rem', padding: '0 0.5rem', display: 'flex', alignItems: 'center', gap: '0.75rem' }}>
        <div style={{
          background: 'linear-gradient(135deg, #8B5CF6, #7C3AED)',
          width: '36px',
          height: '36px',
          borderRadius: 'var(--radius-lg)',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          boxShadow: '0 0 20px rgba(139, 92, 246, 0.4)'
        }}>
          <Activity size={20} color="white" />
        </div>
        <div>
          <h1 style={{ fontSize: '1rem', fontWeight: 700, color: '#FAFAF9', letterSpacing: '-0.025em', lineHeight: 1.2 }}>
            Utilization Agent
          </h1>
          <p style={{ fontSize: '0.65rem', color: 'var(--text-sidebar-muted)', fontWeight: 500, letterSpacing: '0.05em', textTransform: 'uppercase' }}>
            Agent 10
          </p>
        </div>
      </div>

      {/* Navigation */}
      <nav style={{ display: 'flex', flexDirection: 'column', gap: '0.25rem', flex: 1 }}>
        <p style={{ 
          fontSize: '0.65rem', fontWeight: 600, color: 'var(--text-sidebar-muted)', 
          textTransform: 'uppercase', letterSpacing: '0.08em', padding: '0 0.75rem', marginBottom: '0.5rem' 
        }}>
          Dashboards
        </p>
        {NAV_ITEMS.slice(0, 5).map((item) => (
          <NavLink key={item.href} href={item.href} icon={<item.icon size={18} />} label={item.label} active={pathname === item.href} />
        ))}

        <div style={{ height: '1px', background: 'rgba(255,255,255,0.06)', margin: '0.75rem 0' }} />

        <p style={{ 
          fontSize: '0.65rem', fontWeight: 600, color: 'var(--text-sidebar-muted)', 
          textTransform: 'uppercase', letterSpacing: '0.08em', padding: '0 0.75rem', marginBottom: '0.5rem' 
        }}>
          System
        </p>
        {NAV_ITEMS.slice(5).map((item) => (
          <NavLink key={item.href} href={item.href} icon={<item.icon size={18} />} label={item.label} active={pathname === item.href} />
        ))}
      </nav>

      {/* Footer */}
      <div style={{ 
        marginTop: 'auto', 
        padding: '1rem', 
        backgroundColor: 'var(--bg-sidebar-hover)', 
        borderRadius: 'var(--radius-lg)',
        border: '1px solid rgba(255,255,255,0.06)'
      }}>
        <p style={{ fontWeight: 600, color: 'var(--text-sidebar)', fontSize: '0.8rem', marginBottom: '0.25rem' }}>
          ITC Infotech
        </p>
        <p style={{ fontSize: '0.7rem', color: 'var(--text-sidebar-muted)' }}>
          Hackathon 2026 | Formula v1.0
        </p>
      </div>
    </aside>
  );
}

function NavLink({ href, icon, label, active = false }: { href: string; icon: React.ReactNode; label: string; active?: boolean }) {
  return (
    <Link href={href} style={{
      display: 'flex',
      alignItems: 'center',
      gap: '0.75rem',
      padding: '0.6rem 0.75rem',
      borderRadius: 'var(--radius-md)',
      color: active ? '#FAFAF9' : 'var(--text-sidebar-muted)',
      backgroundColor: active ? 'rgba(139, 92, 246, 0.2)' : 'transparent',
      borderLeft: active ? '3px solid #8B5CF6' : '3px solid transparent',
      transition: 'all 0.2s ease',
      fontWeight: active ? 600 : 500,
      fontSize: '0.85rem',
    }}>
      <span style={{ opacity: active ? 1 : 0.6 }}>{icon}</span>
      {label}
    </Link>
  );
}
