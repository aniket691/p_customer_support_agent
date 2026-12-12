import type { ReactNode } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useAuth } from "../../hooks/useAuth";
import { Button } from "../ui/Button";

interface AppLayoutProps {
  children: ReactNode;
}

export function AppLayout({ children }: AppLayoutProps) {
  const { user, activeOrg, setActiveOrgId, isAuthenticated, logout } = useAuth();
  const navigate = useNavigate();

  const handleLogout = async () => {
    await logout();
    navigate("/login", { replace: true });
  };

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100">
      <header className="border-b border-slate-800 bg-slate-900/60 backdrop-blur">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-4 px-4 py-4 sm:px-6">
          <div className="flex items-center gap-4">
            <Link to="/" className="flex items-center gap-2 text-lg font-bold tracking-tight">
              <span className="inline-flex h-8 w-8 items-center justify-center rounded-lg bg-indigo-600 text-sm font-bold text-white">
                AS
              </span>
              <span>AegisSupport</span>
            </Link>

            {isAuthenticated && user && user.memberships.length > 0 ? (
              <select
                aria-label="Active organization"
                value={activeOrg?.organization_id ?? ""}
                onChange={(e) => {
                  setActiveOrgId(e.target.value);
                  navigate("/dashboard");
                }}
                className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs font-medium text-slate-200 focus:outline-none focus:ring-2 focus:ring-indigo-500"
              >
                {user.memberships.map((m) => (
                  <option key={m.organization_id} value={m.organization_id}>
                    {m.organization_name} ({m.role})
                  </option>
                ))}
              </select>
            ) : null}
          </div>

          <nav className="flex items-center gap-4 text-sm text-slate-300">
            <Link to="/" className="hover:text-white">
              Overview
            </Link>
            {isAuthenticated ? (
              <>
                <Link to="/dashboard" className="hover:text-white">
                  Dashboard
                </Link>
                {activeOrg ? (
                  <>
                    <Link to="/chat" className="hover:text-white">
                      Support chat
                    </Link>
                    <Link to="/inbox" className="hover:text-white">
                      Inbox
                    </Link>
                    <Link to="/knowledge" className="hover:text-white">
                      Knowledge
                    </Link>
                    <Link to="/tools" className="hover:text-white">
                      Tools
                    </Link>
                    <Link to="/forms" className="hover:text-white">
                      Autofill
                    </Link>
                    <Link
                      to={`/organizations/${activeOrg.organization_id}/members`}
                      className="hover:text-white"
                    >
                      Members
                    </Link>
                    <Link
                      to={`/organizations/${activeOrg.organization_id}/settings`}
                      className="hover:text-white"
                    >
                      Settings
                    </Link>
                  </>
                ) : null}
                <Button variant="secondary" onClick={handleLogout}>
                  Sign out
                </Button>
              </>
            ) : (
              <>
                <Link to="/login" className="hover:text-white">
                  Sign in
                </Link>
                <Link
                  to="/register"
                  className="rounded-lg bg-indigo-600 px-3 py-1.5 font-medium text-white hover:bg-indigo-500"
                >
                  Get started
                </Link>
              </>
            )}
          </nav>
        </div>
      </header>
      <main className="mx-auto max-w-6xl px-4 py-8 sm:px-6">{children}</main>
    </div>
  );
}
