import { Link } from "react-router-dom";
import { Card } from "../../components/ui/Card";
import { useAuth } from "../../hooks/useAuth";

export function DashboardPage() {
  const { user, activeOrg } = useAuth();

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-white">
            Welcome, {user?.full_name}
          </h1>
          <p className="mt-1 text-sm text-slate-400">
            Active workspace:{" "}
            <span className="font-medium text-slate-200">
              {activeOrg?.organization_name ?? "None"}
            </span>{" "}
            {activeOrg ? `(${activeOrg.role})` : ""}
          </p>
        </div>

        <Link
          to="/organizations/new"
          className="inline-flex items-center justify-center rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-500"
        >
          New organization
        </Link>
      </div>

      {activeOrg ? (
        <div className="grid gap-4 sm:grid-cols-2">
          <Card title="Customer Chat">
            <p className="mb-4 text-sm text-slate-300">
              Message the AI agent end to end: intent, planning, verified reply, and
              resolved or escalated status.
            </p>
            <Link
              to="/chat"
              className="text-sm font-medium text-indigo-400 hover:text-indigo-300"
            >
              Open support chat →
            </Link>
          </Card>

          <Card title="Support Inbox">
            <p className="mb-4 text-sm text-slate-300">
              Work every customer ticket in one place, filter by status, reply as a human, and
              resolve or assign ownership.
            </p>
            <Link
              to="/inbox"
              className="text-sm font-medium text-indigo-400 hover:text-indigo-300"
            >
              Open support inbox →
            </Link>
          </Card>

          <Card title="Customer Portal">
            <p className="mb-4 text-sm text-slate-300">
              Share this public link. Customers sign in, open tickets, chat with the AI, and ask
              for a human when they need one.
            </p>
            <a
              href={`/support/${activeOrg.organization_slug}`}
              target="_blank"
              rel="noreferrer"
              className="text-sm font-medium text-indigo-400 hover:text-indigo-300"
            >
              Open customer portal ↗
            </a>
          </Card>

          <Card title="Knowledge Base">
            <p className="mb-4 text-sm text-slate-300">
              Add policies and FAQs. The agent retrieves tenant-scoped chunks and cites
              them in verified answers.
            </p>
            <Link
              to="/knowledge"
              className="text-sm font-medium text-indigo-400 hover:text-indigo-300"
            >
              Manage knowledge →
            </Link>
          </Card>

          <Card title="Organization Settings">
            <p className="mb-4 text-sm text-slate-300">
              Configure tenant profile, timezone, and default support contact settings.
            </p>
            <Link
              to={`/organizations/${activeOrg.organization_id}/settings`}
              className="text-sm font-medium text-indigo-400 hover:text-indigo-300"
            >
              Open settings →
            </Link>
          </Card>

          <Card title="Tools & Approvals">
            <p className="mb-4 text-sm text-slate-300">
              Register schema-validated tools, test them safely, and approve high-risk actions
              before the agent executes them.
            </p>
            <Link
              to="/tools"
              className="text-sm font-medium text-indigo-400 hover:text-indigo-300"
            >
              Manage tools →
            </Link>
          </Card>

          <Card title="Team & RBAC">
            <p className="mb-4 text-sm text-slate-300">
              Invite team members and manage owner, admin, agent, and viewer permissions.
            </p>
            <Link
              to={`/organizations/${activeOrg.organization_id}/members`}
              className="text-sm font-medium text-indigo-400 hover:text-indigo-300"
            >
              Manage members →
            </Link>
          </Card>
        </div>
      ) : null}

      <Card title="Your Organizations">
        {user?.memberships.length ? (
          <ul className="divide-y divide-slate-800">
            {user.memberships.map((m) => (
              <li
                key={m.organization_id}
                className="flex items-center justify-between py-3 text-sm"
              >
                <div>
                  <p className="font-medium text-slate-100">{m.organization_name}</p>
                  <p className="text-xs text-slate-400">/{m.organization_slug}</p>
                </div>
                <span className="rounded-full border border-indigo-500/30 bg-indigo-500/10 px-2.5 py-0.5 text-xs font-medium uppercase text-indigo-300">
                  {m.role}
                </span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-sm text-slate-400">No organization memberships found.</p>
        )}
      </Card>
    </div>
  );
}
