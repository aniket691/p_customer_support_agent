import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { Link, useNavigate } from "react-router-dom";
import { z } from "zod";
import { Button } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { FormField } from "../../components/ui/FormField";
import { useAuth } from "../../hooks/useAuth";
import { ApiClientError } from "../../lib/apiClient";

const registerSchema = z.object({
  full_name: z.string().min(1, "Full name is required.").max(120),
  organization_name: z.string().min(2, "Organization name must be at least 2 characters.").max(120),
  email: z.string().email("Enter a valid email address."),
  password: z
    .string()
    .min(12, "Password must be at least 12 characters.")
    .regex(/[A-Z]/, "Include at least one uppercase letter.")
    .regex(/[a-z]/, "Include at least one lowercase letter.")
    .regex(/\d/, "Include at least one digit.")
    .regex(/[^A-Za-z0-9]/, "Include at least one special character."),
});

type RegisterFormValues = z.infer<typeof registerSchema>;

export function RegisterPage() {
  const { register: registerAccount } = useAuth();
  const navigate = useNavigate();
  const [serverError, setServerError] = useState<string | null>(null);

  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<RegisterFormValues>({
    resolver: zodResolver(registerSchema),
  });

  const onSubmit = async (values: RegisterFormValues) => {
    setServerError(null);
    try {
      await registerAccount(values);
      navigate("/dashboard", { replace: true });
    } catch (err) {
      setServerError(
        err instanceof ApiClientError
          ? err.message
          : "Unable to create workspace. Please try again."
      );
    }
  };

  return (
    <div className="mx-auto max-w-md py-8">
      <Card title="Create your workspace">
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
            id="full_name"
            type="text"
            label="Full name"
            placeholder="Alex Rivera"
            autoComplete="name"
            registration={register("full_name")}
            error={errors.full_name}
          />

          <FormField
            id="organization_name"
            type="text"
            label="Organization name"
            placeholder="Acme Support"
            registration={register("organization_name")}
            error={errors.organization_name}
          />

          <FormField
            id="email"
            type="email"
            label="Work email"
            placeholder="alex@acme.io"
            autoComplete="email"
            registration={register("email")}
            error={errors.email}
          />

          <FormField
            id="password"
            type="password"
            label="Password"
            placeholder="Min 12 chars with upper, lower, digit, symbol"
            autoComplete="new-password"
            registration={register("password")}
            error={errors.password}
          />

          <Button type="submit" isLoading={isSubmitting} className="w-full">
            Create organization
          </Button>
        </form>

        <p className="mt-4 text-center text-sm text-slate-400">
          Already have an account?{" "}
          <Link to="/login" className="font-medium text-indigo-400 hover:text-indigo-300">
            Sign in
          </Link>
        </p>
      </Card>
    </div>
  );
}
