import { useState, type ReactNode } from "react";
import { NavLink, Outlet, useNavigate } from "react-router-dom";
import { Icon } from "@/components/Icon";
import { ChangePasswordModal } from "@/features/authentication/ChangePasswordModal";
import { useAuth } from "@/hooks/useAuth";

function Brand() {
  return (
    <div className="brand">
      <svg width="34" height="34" viewBox="0 0 64 64" aria-hidden="true">
        <rect width="64" height="64" rx="14" fill="#123036" />
        <ellipse cx="32" cy="33" rx="17" ry="13" fill="none" stroke="#2dd4bf" strokeWidth="4" />
        <circle cx="32" cy="33" r="4" fill="#fbbf24" />
      </svg>
      <div>
        <div className="brand-name">MAACS</div>
        <div className="brand-sub">Fetal ultrasound AI</div>
      </div>
    </div>
  );
}

function NavItem({ to, icon, children }: { to: string; icon: string; children: ReactNode }) {
  return (
    <NavLink to={to} end={to === "/"} className={({ isActive }) => `nav-item ${isActive ? "active" : ""}`}>
      <Icon name={icon} />
      <span>{children}</span>
    </NavLink>
  );
}

export function Layout() {
  const { user, logout, hasRole } = useAuth();
  const navigate = useNavigate();
  const [passwordOpen, setPasswordOpen] = useState(false);
  return (
    <div className="shell">
      <aside className="sidebar">
        <Brand />
        <nav className="nav">
          <NavItem to="/" icon="dashboard">
            Dashboard
          </NavItem>
          <NavItem to="/patients" icon="patients">
            Patients
          </NavItem>
          <NavItem to="/worklist" icon="worklist">
            Worklist
          </NavItem>
          <NavItem to="/models" icon="models">
            AI models
          </NavItem>
          {hasRole("admin") && (
            <>
              <div className="nav-section">Administration</div>
              <NavItem to="/users" icon="users">
                Users
              </NavItem>
              <NavItem to="/audit" icon="audit">
                Audit log
              </NavItem>
            </>
          )}
        </nav>
        <div className="sidebar-foot">
          <div className="user-chip">
            <div className="avatar">{user?.full_name?.[0]?.toUpperCase() ?? "?"}</div>
            <div className="user-meta">
              <div className="user-name">{user?.full_name}</div>
              <div className="user-role">{user?.role}</div>
            </div>
          </div>
          <div className="sidebar-actions">
            <button className="btn btn-ghost-dark btn-sm" onClick={() => setPasswordOpen(true)}>
              <Icon name="key" size={15} /> Password
            </button>
            <button
              className="btn btn-ghost-dark btn-sm"
              onClick={() => {
                logout();
                navigate("/login");
              }}
            >
              <Icon name="logout" size={15} /> Sign out
            </button>
          </div>
          <div className="disclaimer-mini">Decision support only. Clinician review required.</div>
        </div>
      </aside>
      <main className="main">
        <Outlet />
      </main>
      {passwordOpen && <ChangePasswordModal onClose={() => setPasswordOpen(false)} />}
    </div>
  );
}

export function PageHeader({ title, subtitle, actions, back }: { title: ReactNode; subtitle?: ReactNode; actions?: ReactNode; back?: { to: string; label: string } }) {
  const navigate = useNavigate();
  return (
    <header className="page-head">
      <div>
        {back && (
          <button className="back-link" onClick={() => navigate(back.to)}>
            <Icon name="back" size={15} /> {back.label}
          </button>
        )}
        <h1>{title}</h1>
        {subtitle && <div className="page-sub">{subtitle}</div>}
      </div>
      {actions && <div className="page-actions">{actions}</div>}
    </header>
  );
}
