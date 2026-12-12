import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Button } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { useAuth } from "../../hooks/useAuth";
import { ApiClientError } from "../../lib/apiClient";
import {
  formAutofillService,
  type FormProfile,
  type FormProfileCreate,
} from "../../services/formAutofillService";

const TOKEN_OPTIONS = [
  "customer.name",
  "customer.first_name",
  "customer.last_name",
  "customer.email",
  "customer.external_id",
  "ticket.id",
  "ticket.subject",
  "ticket.status",
  "ticket.priority",
  "organization.name",
  "agent.name",
  "agent.email",
];

interface MappingRow {
  key: string;
  value: string;
}

function errorMessage(error: unknown): string {
  if (error instanceof ApiClientError) return error.message;
  if (error instanceof Error) return error.message;
  return "Something went wrong.";
}

export function FormProfilesPage() {
  const { activeOrg } = useAuth();
  const orgId = activeOrg?.organization_id;
  const canManage = activeOrg?.role === "owner" || activeOrg?.role === "admin";
  const queryClient = useQueryClient();

  const [name, setName] = useState("");
  const [domain, setDomain] = useState("");
  const [rows, setRows] = useState<MappingRow[]>([{ key: "", value: "" }]);
  const [formError, setFormError] = useState<string | null>(null);

  const profilesQuery = useQuery({
    queryKey: ["form-profiles", orgId],
    queryFn: () => formAutofillService.list(orgId as string),
    enabled: Boolean(orgId),
  });

  const invalidate = () =>
    queryClient.invalidateQueries({ queryKey: ["form-profiles", orgId] });

  const createMutation = useMutation({
    mutationFn: (payload: FormProfileCreate) =>
      formAutofillService.create(orgId as string, payload),
    onSuccess: async () => {
      setName("");
      setDomain("");
      setRows([{ key: "", value: "" }]);
      setFormError(null);
      await invalidate();
    },
    onError: (error) => setFormError(errorMessage(error)),
  });

  const toggleMutation = useMutation({
    mutationFn: (profile: FormProfile) =>
      formAutofillService.update(orgId as string, profile.id, {
        is_active: !profile.is_active,
      }),
    onSuccess: invalidate,
  });

  const deleteMutation = useMutation({
    mutationFn: (profileId: string) =>
      formAutofillService.remove(orgId as string, profileId),
    onSuccess: invalidate,
  });

  if (!orgId) {
    return (
      <Card title="Form autofill">
        <p className="text-sm text-slate-400">
          Select or create an organization before managing form profiles.
        </p>
      </Card>
    );
  }

  const submit = (event: FormEvent) => {
    event.preventDefault();
    setFormError(null);

    const fieldMappings: Record<string, string> = {};
    for (const row of rows) {
      const key = row.key.trim();
      const value = row.value.trim();
      if (key && value) fieldMappings[key] = value;
    }

    if (!name.trim() || !domain.trim()) {
      setFormError("Name and domain are required.");
      return;
    }

    createMutation.mutate({
      name: name.trim(),
      domain: domain.trim(),
      field_mappings: fieldMappings,
    });
  };

  const updateRow = (index: number, patch: Partial<MappingRow>) => {
    setRows((current) =>
      current.map((row, rowIndex) => (rowIndex === index ? { ...row, ...patch } : row))
    );
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight text-white">Form autofill</h1>
        <p className="mt-1 text-sm text-slate-400">
          Map external website fields to AegisSupport data. The Chrome extension uses
          these profiles when a staff member scans a page.
        </p>
      </div>

      {canManage ? (
        <Card title="New profile">
          <form onSubmit={submit} className="space-y-4">
            <div className="grid gap-4 sm:grid-cols-2">
              <label className="block text-sm">
                <span className="mb-1 block text-slate-300">Name</span>
                <input
                  value={name}
                  onChange={(event) => setName(event.target.value)}
                  placeholder="CRM lead form"
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 focus:outline-none focus:ring-2 focus:ring-indigo-500"
                />
              </label>
              <label className="block text-sm">
                <span className="mb-1 block text-slate-300">Domain</span>
                <input
                  value={domain}
                  onChange={(event) => setDomain(event.target.value)}
                  placeholder="crm.example.com"
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 focus:outline-none focus:ring-2 focus:ring-indigo-500"
                />
              </label>
            </div>

            <div className="space-y-2">
              <p className="text-sm text-slate-300">Field mappings</p>
              {rows.map((row, index) => (
                <div key={index} className="flex flex-col gap-2 sm:flex-row">
                  <input
                    value={row.key}
                    onChange={(event) => updateRow(index, { key: event.target.value })}
                    placeholder="Field name/id (e.g. email)"
                    aria-label={`Field key ${index + 1}`}
                    className="flex-1 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 focus:outline-none focus:ring-2 focus:ring-indigo-500"
                  />
                  <input
                    value={row.value}
                    onChange={(event) => updateRow(index, { value: event.target.value })}
                    placeholder="customer.email or literal:value"
                    list="autofill-token-options"
                    aria-label={`Field value ${index + 1}`}
                    className="flex-1 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 focus:outline-none focus:ring-2 focus:ring-indigo-500"
                  />
                  <Button
                    type="button"
                    variant="secondary"
                    onClick={() =>
                      setRows((current) =>
                        current.length === 1
                          ? [{ key: "", value: "" }]
                          : current.filter((_, rowIndex) => rowIndex !== index)
                      )
                    }
                  >
                    Remove
                  </Button>
                </div>
              ))}
              <datalist id="autofill-token-options">
                {TOKEN_OPTIONS.map((token) => (
                  <option key={token} value={token} />
                ))}
              </datalist>
              <Button
                type="button"
                variant="secondary"
                onClick={() => setRows((current) => [...current, { key: "", value: "" }])}
              >
                Add mapping
              </Button>
            </div>

            {formError ? <p className="text-sm text-rose-400">{formError}</p> : null}
            <Button type="submit" disabled={createMutation.isPending}>
              {createMutation.isPending ? "Saving..." : "Create profile"}
            </Button>
          </form>
        </Card>
      ) : (
        <Card title="Read-only">
          <p className="text-sm text-slate-400">
            Only owners and admins can create or edit form profiles.
          </p>
        </Card>
      )}

      <Card title="Profiles">
        {profilesQuery.isLoading ? (
          <p className="text-sm text-slate-400">Loading profiles...</p>
        ) : profilesQuery.isError ? (
          <p className="text-sm text-rose-400">{errorMessage(profilesQuery.error)}</p>
        ) : (profilesQuery.data ?? []).length === 0 ? (
          <p className="text-sm text-slate-400">
            No profiles yet. Heuristics still fill common fields such as email and
            subject.
          </p>
        ) : (
          <ul className="divide-y divide-slate-800">
            {(profilesQuery.data ?? []).map((profile) => (
              <li
                key={profile.id}
                className="flex flex-col gap-2 py-3 sm:flex-row sm:items-center sm:justify-between"
              >
                <div>
                  <p className="text-sm font-medium text-white">
                    {profile.name}{" "}
                    <span className="text-slate-500">· {profile.domain}</span>
                  </p>
                  <p className="text-xs text-slate-400">
                    {Object.keys(profile.field_mappings).length} mapping(s) ·{" "}
                    {profile.is_active ? "active" : "disabled"}
                  </p>
                </div>
                {canManage ? (
                  <div className="flex gap-2">
                    <Button
                      variant="secondary"
                      onClick={() => toggleMutation.mutate(profile)}
                      disabled={toggleMutation.isPending}
                    >
                      {profile.is_active ? "Disable" : "Enable"}
                    </Button>
                    <Button
                      variant="secondary"
                      onClick={() => {
                        if (window.confirm(`Delete profile for ${profile.domain}?`)) {
                          deleteMutation.mutate(profile.id);
                        }
                      }}
                      disabled={deleteMutation.isPending}
                    >
                      Delete
                    </Button>
                  </div>
                ) : null}
              </li>
            ))}
          </ul>
        )}
      </Card>

      <Card title="Install the extension">
        <ol className="list-decimal space-y-1 pl-5 text-sm text-slate-300">
          <li>
            Open <code className="text-slate-100">chrome://extensions</code> and enable
            Developer mode.
          </li>
          <li>
            Click <strong>Load unpacked</strong> and select the{" "}
            <code className="text-slate-100">extension/</code> directory in this repository.
          </li>
          <li>Sign in with your staff account, open a form, then scan the page.</li>
        </ol>
      </Card>
    </div>
  );
}
