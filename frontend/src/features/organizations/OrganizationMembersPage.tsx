import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { useParams } from "react-router-dom";
import { z } from "zod";
import { Button } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { FormField } from "../../components/ui/FormField";
import { useAuth } from "../../hooks/useAuth";
import { ApiClientError } from "../../lib/apiClient";
import { organizationService } from "../../services/organizationService";
import type { OrgRole } from "../../types/api";

const addMemberSchema = z.object({
  email: z.string().email("Enter a valid user email address."),
  role: z.enum(["owner", "admin", "agent", "viewer"]),
});

type AddMemberValues = z.infer<typeof addMemberSchema>;

export function OrganizationMembersPage() {
  const { orgId = "" } = useParams<{ orgId: string }>();
  const { user } = useAuth();
  const queryClient = useQueryClient();
  const [actionError, setActionError] = useState<string | null>(null);

  const currentMembership = user?.memberships.find((m) => m.organization_id === orgId);
  const currentRole = currentMembership?.role;
  const canManage = currentRole === "owner" || currentRole === "admin";
  const isOwner = currentRole === "owner";

  const { data: members = [], isLoading, isError, error } = useQuery({
    queryKey: ["organization-members", orgId],
    queryFn: () => organizationService.listMembers(orgId),
    enabled: Boolean(orgId),
  });

  const {
    register,
    handleSubmit,
    reset,
    formState: { errors },
  } = useForm<AddMemberValues>({
    resolver: zodResolver(addMemberSchema),
    defaultValues: { email: "", role: "agent" },
  });

  const addMutation = useMutation({
    mutationFn: (values: AddMemberValues) => organizationService.addMember(orgId, values),
    onSuccess: async () => {
      setActionError(null);
      reset({ email: "", role: "agent" });
      await queryClient.invalidateQueries({ queryKey: ["organization-members", orgId] });
    },
    onError: (err) => {
      setActionError(err instanceof ApiClientError ? err.message : "Failed to add member.");
    },
  });

  const updateRoleMutation = useMutation({
    mutationFn: ({ memberId, role }: { memberId: string; role: OrgRole }) =>
      organizationService.updateMemberRole(orgId, memberId, { role }),
    onSuccess: async () => {
      setActionError(null);
      await queryClient.invalidateQueries({ queryKey: ["organization-members", orgId] });
    },
    onError: (err) => {
      setActionError(err instanceof ApiClientError ? err.message : "Failed to update role.");
    },
  });

  const removeMutation = useMutation({
    mutationFn: (memberId: string) => organizationService.removeMember(orgId, memberId),
    onSuccess: async () => {
      setActionError(null);
      await queryClient.invalidateQueries({ queryKey: ["organization-members", orgId] });
    },
    onError: (err) => {
      setActionError(err instanceof ApiClientError ? err.message : "Failed to remove member.");
    },
  });

  const assignableRoles: OrgRole[] = isOwner
    ? ["owner", "admin", "agent", "viewer"]
    : ["admin", "agent", "viewer"];

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight text-white">Team Members</h1>
        <p className="mt-1 text-sm text-slate-400">
          Manage organization access and role-based permissions.
        </p>
      </div>

      {actionError ? (
        <div
          role="alert"
          className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-4 py-2 text-sm text-rose-300"
        >
          {actionError}
        </div>
      ) : null}

      {canManage ? (
        <Card title="Add Team Member">
          <form
            onSubmit={handleSubmit((values) => addMutation.mutate(values))}
            className="grid gap-4 sm:grid-cols-[1fr_180px_auto] sm:items-end"
            noValidate
          >
            <FormField
              id="invite-email"
              type="email"
              label="User email"
              placeholder="teammate@company.com"
              registration={register("email")}
              error={errors.email}
            />
            <div className="space-y-1.5">
              <label htmlFor="invite-role" className="block text-sm font-medium text-slate-200">
                Role
              </label>
              <select
                id="invite-role"
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 focus:outline-none focus:ring-2 focus:ring-indigo-500"
                {...register("role")}
              >
                {assignableRoles.map((r) => (
                  <option key={r} value={r}>
                    {r}
                  </option>
                ))}
              </select>
            </div>
            <Button type="submit" isLoading={addMutation.isPending}>
              Add member
            </Button>
          </form>
        </Card>
      ) : null}

      <Card title="Members">
        {isLoading ? (
          <p className="text-sm text-slate-400">Loading members...</p>
        ) : isError ? (
          <p role="alert" className="text-sm text-rose-400">
            {error instanceof Error ? error.message : "Failed to load members."}
          </p>
        ) : (
          <div className="divide-y divide-slate-800">
            {members.map((member) => {
              const targetProtected = member.role === "owner" && !isOwner;
              return (
                <div
                  key={member.id}
                  className="flex flex-col gap-3 py-3 sm:flex-row sm:items-center sm:justify-between"
                >
                  <div>
                    <p className="font-medium text-slate-100">{member.full_name}</p>
                    <p className="text-xs text-slate-400">{member.email}</p>
                  </div>

                  <div className="flex items-center gap-3">
                    {canManage && !targetProtected ? (
                      <>
                        <select
                          aria-label={`Role for ${member.email}`}
                          value={member.role}
                          onChange={(e) =>
                            updateRoleMutation.mutate({
                              memberId: member.id,
                              role: e.target.value as OrgRole,
                            })
                          }
                          className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1 text-xs text-slate-100"
                        >
                          {assignableRoles.map((r) => (
                            <option key={r} value={r}>
                              {r}
                            </option>
                          ))}
                        </select>
                        <Button
                          variant="ghost"
                          onClick={() => removeMutation.mutate(member.id)}
                          disabled={removeMutation.isPending}
                        >
                          Remove
                        </Button>
                      </>
                    ) : (
                      <span className="rounded-full border border-indigo-500/30 bg-indigo-500/10 px-2.5 py-0.5 text-xs font-medium uppercase text-indigo-300">
                        {member.role}
                      </span>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </Card>
    </div>
  );
}
