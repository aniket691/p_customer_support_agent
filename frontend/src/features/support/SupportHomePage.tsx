import { zodResolver } from "@hookform/resolvers/zod";
import { useCallback, useEffect, useState, type FormEvent } from "react";
import { useForm } from "react-hook-form";
import { Link, useNavigate } from "react-router-dom";
import { z } from "zod";
import { Button } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { FormField } from "../../components/ui/FormField";
import { PriorityChip, TicketStatusChip } from "../../components/ui/TicketStatusChip";
import { useSupportAuth } from "../../hooks/useSupportAuth";
import { ApiClientError } from "../../lib/apiClient";
import { formatDateTime } from "../../lib/format";
import { supportService } from "../../services/supportService";
import type { PortalConversationOut } from "../../types/api";

const authSchema = z.object({
  name: z.string().optional(),
  email: z.string().email("Enter a valid email address."),
  password: z.string().min(1, "Password is required."),
});

type AuthFormValues = z.infer<typeof authSchema>;

function SupportAuthPanel() {
  const { login, register: registerCustomer } = useSupportAuth();
  const [mode, setMode] = useState<"login" | "register">("login");
  const [serverError, setServerError] = useState<string | null>(null);
  const {
    register,
    handleSubmit,
    setError,
    formState: { errors, isSubmitting },
  } = useForm<AuthFormValues>({
    resolver: zodResolver(authSchema),
    defaultValues: { name: "", email: "", password: "" },
  });

  const onSubmit = async (values: AuthFormValues) => {
    setServerError(null);
    if (mode === "register") {
      if (!values.name?.trim()) {
        setError("name", { message: "Tell us your name." });
        return;
      }
      if (values.password.length < 12) {
        setError("password", { message: "Use at least 12 characters." });
        return;
      }
    }
    try {
      if (mode === "login") {
        await login(values.email, values.password);
      } else {
        await registerCustomer(values.name!.trim(), values.email, values.password);
      }
    } catch (err) {
      setServerError(
        err instanceof ApiClientError ? err.message : "Unable to continue. Please try again."
      );
    }
  };

  return (
    <div className="mx-auto max-w-md">
      <Card title={mode === "login" ? "Sign in to get support" : "Create a support account"}>
        <form onSubmit={handleSubmit(onSubmit)} className="space-y-4" noValidate>
          {serverError ? (
            <div
              role="alert"
              className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-sm text-rose-300"
            >
              {serverError}
            </div>
          ) : null}

          {mode === "register" ? (
            <FormField
              id="name"
              label="Your name"
              placeholder="Cara Customer"
              autoComplete="name"
              registration={register("name")}
              error={errors.name}
            />
          ) : null}

          <FormField
            id="email"
            type="email"
            label="Email"
            placeholder="you@example.com"
            autoComplete="email"
            registration={register("email")}
            error={errors.email}
          />

          <FormField
            id="password"
            type="password"
            label="Password"
            placeholder={mode === "register" ? "At least 12 characters" : "Enter your password"}
            autoComplete={mode === "register" ? "new-password" : "current-password"}
            registration={register("password")}
            error={errors.password}
          />

          <Button type="submit" isLoading={isSubmitting} className="w-full">
            {mode === "login" ? "Sign in" : "Create account"}
          </Button>
        </form>

        <p className="mt-4 text-center text-sm text-slate-400">
          {mode === "login" ? "New here?" : "Already have an account?"}{" "}
          <button
            type="button"
            onClick={() => {
              setMode(mode === "login" ? "register" : "login");
              setServerError(null);
            }}
            className="font-medium text-indigo-400 hover:text-indigo-300"
          >
            {mode === "login" ? "Create an account" : "Sign in"}
          </button>
        </p>
      </Card>
    </div>
  );
}

function NewTicketForm({ onCreated }: { onCreated: (ticket: PortalConversationOut) => void }) {
  const { orgSlug, token } = useSupportAuth();
  const [subject, setSubject] = useState("");
  const [message, setMessage] = useState("");
  const [isCreating, setIsCreating] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault();
    if (!token || isCreating) {
      return;
    }
    if (!subject.trim() && !message.trim()) {
      setError("Add a subject or describe your issue.");
      return;
    }
    setIsCreating(true);
    setError(null);
    try {
      const ticket = await supportService.createTicket(orgSlug, token, {
        subject: subject.trim() || undefined,
        initial_message: message.trim() || undefined,
      });
      setSubject("");
      setMessage("");
      onCreated(ticket);
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Could not open the ticket.");
    } finally {
      setIsCreating(false);
    }
  };

  return (
    <Card title="Open a new ticket">
      <form onSubmit={handleSubmit} className="space-y-3">
        {error ? (
          <div
            role="alert"
            className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-sm text-rose-300"
          >
            {error}
          </div>
        ) : null}
        <div className="space-y-1.5">
          <label htmlFor="ticket-subject" className="block text-sm font-medium text-slate-200">
            Subject
          </label>
          <input
            id="ticket-subject"
            value={subject}
            onChange={(event) => setSubject(event.target.value)}
            maxLength={255}
            placeholder="Where is my order?"
            className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 placeholder-slate-500 focus:outline-none focus:ring-2 focus:ring-indigo-500"
          />
        </div>
        <div className="space-y-1.5">
          <label htmlFor="ticket-message" className="block text-sm font-medium text-slate-200">
            How can we help?
          </label>
          <textarea
            id="ticket-message"
            value={message}
            onChange={(event) => setMessage(event.target.value)}
            maxLength={5000}
            rows={3}
            placeholder="Describe the issue and any order or account details."
            className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 placeholder-slate-500 focus:outline-none focus:ring-2 focus:ring-indigo-500"
          />
        </div>
        <Button type="submit" isLoading={isCreating}>
          Open ticket
        </Button>
      </form>
    </Card>
  );
}

function TicketList() {
  const { orgSlug, token } = useSupportAuth();
  const navigate = useNavigate();
  const [tickets, setTickets] = useState<PortalConversationOut[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!token) {
      return;
    }
    setIsLoading(true);
    try {
      const data = await supportService.listTickets(orgSlug, token);
      setTickets(data.items);
      setError(null);
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Could not load your tickets.");
    } finally {
      setIsLoading(false);
    }
  }, [orgSlug, token]);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <div className="space-y-6">
      <NewTicketForm
        onCreated={(ticket) => navigate(`/support/${orgSlug}/tickets/${ticket.id}`)}
      />

      <Card title="Your tickets">
        {error ? (
          <div
            role="alert"
            className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-sm text-rose-300"
          >
            {error}
          </div>
        ) : null}

        {isLoading ? (
          <p className="text-sm text-slate-400">Loading tickets...</p>
        ) : tickets.length === 0 ? (
          <p className="text-sm text-slate-400">
            You have no tickets yet. Open one above and our AI agent will help right away.
          </p>
        ) : (
          <ul className="space-y-2">
            {tickets.map((ticket) => (
              <li key={ticket.id}>
                <Link
                  to={`/support/${orgSlug}/tickets/${ticket.id}`}
                  className="block rounded-lg border border-slate-800 bg-slate-900/40 p-3 transition-colors hover:border-slate-700 hover:bg-slate-800/60"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="min-w-0">
                      <p className="truncate text-sm font-medium text-slate-100">
                        {ticket.subject || "Untitled ticket"}
                      </p>
                      <p className="mt-0.5 text-[11px] text-slate-500">{ticket.ticket_ref}</p>
                    </div>
                    <div className="flex items-center gap-2">
                      <PriorityChip priority={ticket.priority} />
                      <TicketStatusChip status={ticket.status} />
                    </div>
                  </div>
                  <p className="mt-1 text-[11px] text-slate-500">
                    Last activity {formatDateTime(ticket.last_message_at ?? ticket.created_at)}
                  </p>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}

export function SupportHomePage() {
  const { isAuthenticated, isLoading } = useSupportAuth();

  if (isLoading) {
    return (
      <div className="flex min-h-[40vh] items-center justify-center text-sm text-slate-400">
        Restoring your support session...
      </div>
    );
  }

  return isAuthenticated ? <TicketList /> : <SupportAuthPanel />;
}
