import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { useForm } from "react-hook-form";
import { useParams } from "react-router-dom";
import { z } from "zod";
import { Button } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { FormField } from "../../components/ui/FormField";
import { useAuth } from "../../hooks/useAuth";
import { ApiClientError } from "../../lib/apiClient";
import { organizationService } from "../../services/organizationService";

const orgSettingsSchema = z.object({
  name: z.string().min(2, "Name must be at least 2 characters.").max(120),
  timezone: z.string().max(64).optional(),
  support_email: z
    .string()
    .email("Enter a valid support email.")
    .or(z.literal(""))
    .optional(),
});

type OrgSettingsValues = z.infer<typeof orgSettingsSchema>;

export function OrganizationSettingsPage() {
  const { orgId = "" } = useParams<{ orgId: string }>();
  const { user, refreshProfile } = useAuth();
  const queryClient = useQueryClient();
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [serverError, setServerError] = useState<string | null>(null);

  const membership = user?.memberships.find((m) => m.organization_id === orgId);
  const canEdit = membership?.role === "owner";

  const { data: org, isLoading, isError, error } = useQuery({
    queryKey: ["organization", orgId],
    queryFn: () => organizationService.get(orgId),
    enabled: Boolean(orgId),
  });

  const {
    register,
    handleSubmit,
    reset,
    formState: { errors },
  } = useForm<OrgSettingsValues>({
    resolver: zodResolver(orgSettingsSchema),
  });

  useEffect(() => {
    if (org) {
      reset({
        name: org.name,
        timezone: typeof org.settings.timezone === "string" ? org.settings.timezone : "UTC",
        support_email:
          typeof org.settings.support_email === "string" ? org.settings.support_email : "",
      });
    }
  }, [org, reset]);

  const updateMutation = useMutation({
    mutationFn: (values: OrgSettingsValues) =>
      organizationService.update(orgId, {
        name: values.name,
        settings: {
          timezone: values.timezone || "UTC",
          support_email: values.support_email || "",
        },
      }),
    onSuccess: async () => {
      setServerError(null);
      setStatusMessage("Organization settings saved.");
      await queryClient.invalidateQueries({ queryKey: ["organization", orgId] });
      await refreshProfile();
    },
    onError: (err) => {
      setStatusMessage(null);
      setServerError(
        err instanceof ApiClientError ? err.message : "Failed to update organization."
      );
    },
  });

  if (isLoading) {
    return <p className="text-sm text-slate-400">Loading organization settings...</p>;
  }

  if (isError) {
    return (
      <Card title="Organization Settings">
        <p role="alert" className="text-sm text-rose-400">
          {error instanceof Error ? error.message : "Unable to load organization."}
        </p>
      </Card>
    );
  }

  return (
    <div className="mx-auto max-w-2xl space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight text-white">Organization Settings</h1>
        <p className="mt-1 text-sm text-slate-400">
          Tenant slug: <code className="text-slate-200">{org?.slug}</code> • Status:{" "}
          <span className="uppercase text-slate-200">{org?.status}</span>
        </p>
      </div>

      <Card title="General Profile & Support Defaults">
        {!canEdit ? (
          <p className="mb-4 rounded-lg border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-xs text-amber-300">
            Read-only view. Only an organization owner can update organization settings.
          </p>
        ) : null}

        <form
          onSubmit={handleSubmit((values) => updateMutation.mutate(values))}
          className="space-y-4"
          noValidate
        >
          {serverError ? (
            <div
              role="alert"
              className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-sm text-rose-300"
            >
              {serverError}
            </div>
          ) : null}
          {statusMessage ? (
            <div className="rounded-lg border border-emerald-500/40 bg-emerald-500/10 px-3 py-2 text-sm text-emerald-300">
              {statusMessage}
            </div>
          ) : null}

          <FormField
            id="settings-name"
            label="Organization name"
            disabled={!canEdit}
            registration={register("name")}
            error={errors.name}
          />

          <FormField
            id="settings-timezone"
            label="Default timezone"
            placeholder="UTC"
            disabled={!canEdit}
            registration={register("timezone")}
            error={errors.timezone}
          />

          <FormField
            id="settings-support-email"
            type="email"
            label="Support contact email"
            placeholder="support@company.com"
            disabled={!canEdit}
            registration={register("support_email")}
            error={errors.support_email}
          />

          {canEdit ? (
            <Button type="submit" isLoading={updateMutation.isPending}>
              Save settings
            </Button>
          ) : null}
        </form>
      </Card>
    </div>
  );
}
