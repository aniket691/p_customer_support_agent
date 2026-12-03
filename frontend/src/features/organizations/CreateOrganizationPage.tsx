import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { useNavigate } from "react-router-dom";
import { z } from "zod";
import { Button } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { FormField } from "../../components/ui/FormField";
import { useAuth } from "../../hooks/useAuth";
import { ApiClientError } from "../../lib/apiClient";
import { organizationService } from "../../services/organizationService";

const createOrgSchema = z.object({
  name: z.string().min(2, "Organization name must be at least 2 characters.").max(120),
  slug: z
    .string()
    .regex(/^[a-z0-9-]*$/, "Slug may contain only lowercase letters, numbers, and hyphens.")
    .optional(),
});

type CreateOrgValues = z.infer<typeof createOrgSchema>;

export function CreateOrganizationPage() {
  const { setActiveOrgId, refreshProfile } = useAuth();
  const navigate = useNavigate();
  const [serverError, setServerError] = useState<string | null>(null);

  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<CreateOrgValues>({
    resolver: zodResolver(createOrgSchema),
  });

  const onSubmit = async (values: CreateOrgValues) => {
    setServerError(null);
    try {
      const created = await organizationService.create({
        name: values.name,
        slug: values.slug?.trim() ? values.slug.trim() : undefined,
      });
      setActiveOrgId(created.id);
      await refreshProfile();
      navigate("/dashboard", { replace: true });
    } catch (err) {
      setServerError(
        err instanceof ApiClientError ? err.message : "Unable to create organization."
      );
    }
  };

  return (
    <div className="mx-auto max-w-lg py-6">
      <Card title="Create a new organization">
        <form onSubmit={handleSubmit(onSubmit)} className="space-y-4" noValidate>
          {serverError ? (
            <div
              role="alert"
              className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-sm text-rose-300"
            >
              {serverError}
            </div>
          ) : null}

          <FormField
            id="org-name"
            label="Organization name"
            placeholder="Acme Europe"
            registration={register("name")}
            error={errors.name}
          />

          <FormField
            id="org-slug"
            label="Custom slug (optional)"
            placeholder="acme-europe"
            registration={register("slug")}
            error={errors.slug}
          />

          <div className="flex items-center gap-3 pt-2">
            <Button type="submit" isLoading={isSubmitting}>
              Create organization
            </Button>
            <Button type="button" variant="secondary" onClick={() => navigate("/dashboard")}>
              Cancel
            </Button>
          </div>
        </form>
      </Card>
    </div>
  );
}
