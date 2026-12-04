import { useEffect, useState } from "react";
import { Link, Outlet, useParams } from "react-router-dom";
import { Button } from "../../components/ui/Button";
import { useSupportAuth } from "../../hooks/useSupportAuth";
import { supportService } from "../../services/supportService";
import { SupportAuthProvider } from "./SupportAuthContext";

export function SupportPortalLayout() {
  const { orgSlug } = useParams<{ orgSlug: string }>();
  if (!orgSlug) {
    return null;
  }
  return (
    <SupportAuthProvider orgSlug={orgSlug}>
      <SupportShell orgSlug={orgSlug} />
    </SupportAuthProvider>
  );
}

function SupportShell({ orgSlug }: { orgSlug: string }) {
  const { customer, logout } = useSupportAuth();
  const [orgName, setOrgName] = useState<string>("Support");

  useEffect(() => {
    let cancelled = false;
    supportService
      .getOrganization(orgSlug)
      .then((org) => {
        if (!cancelled) {
          setOrgName(org.name);
        }
      })
      .catch(() => {
        // The header falls back to a generic label; the page reports errors.
      });
    return () => {
      cancelled = true;
    };
  }, [orgSlug]);

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100">
      <header className="border-b border-slate-800 bg-slate-900/60 backdrop-blur">
        <div className="mx-auto flex max-w-4xl flex-wrap items-center justify-between gap-3 px-4 py-4 sm:px-6">
          <Link to={`/support/${orgSlug}`} className="flex items-center gap-2">
            <span className="inline-flex h-8 w-8 items-center justify-center rounded-lg bg-indigo-600 text-sm font-bold text-white">
              {orgName.slice(0, 2).toUpperCase()}
            </span>
            <span>
              <span className="block text-sm font-semibold">{orgName}</span>
              <span className="block text-xs text-slate-400">Support portal</span>
            </span>
          </Link>

          {customer ? (
            <div className="flex items-center gap-3 text-sm">
              <span className="hidden text-slate-400 sm:inline">{customer.email}</span>
              <Button variant="secondary" onClick={logout}>
                Sign out
              </Button>
            </div>
          ) : null}
        </div>
      </header>
      <main className="mx-auto max-w-4xl px-4 py-8 sm:px-6">
        <Outlet />
      </main>
    </div>
  );
}
