import { useState } from "react";
import { Link, Navigate, useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { homeFor, useAuth } from "@/lib/session";
import { errorText } from "@/utils/api";
import { Button, Field, Input, Notice } from "@/ui/kit";
import { Wordmark } from "@/ui/Layout";

function AuthFrame({ title, children, footer }) {
  return (
    <div className="min-h-screen flex flex-col">
      <header className="max-w-5xl w-full mx-auto px-5 h-16 flex items-center">
        <Wordmark />
      </header>
      <main className="flex-1 flex items-start justify-center px-5 pt-12 pb-20">
        <div className="w-full max-w-sm">
          <h1 className="text-2xl font-semibold tracking-tight mb-6">{title}</h1>
          {children}
          <p className="text-sm text-muted mt-6">{footer}</p>
        </div>
      </main>
    </div>
  );
}

export function Login() {
  const { user, ready, login } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [params] = useSearchParams();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  if (ready && user) return <Navigate to={homeFor(user)} replace />;

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const u = await login(email, password);
      navigate(location.state?.from || homeFor(u), { replace: true });
    } catch (err) {
      setError(errorText(err));
      setBusy(false);
    }
  };

  return (
    <AuthFrame
      title="Log in"
      footer={
        <>
          New here?{" "}
          <Link to="/signup" className="text-accent hover:underline">
            Create an account
          </Link>
        </>
      }
    >
      {params.get("expired") && <Notice className="mb-4">Your session ended. Log in again.</Notice>}
      <form onSubmit={submit} className="space-y-4">
        <Field label="Email">
          <Input type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
        </Field>
        <Field label="Password">
          <Input
            type="password"
            autoComplete="current-password"
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </Field>
        <Notice tone="error">{error}</Notice>
        <Button type="submit" variant="primary" busy={busy} className="w-full h-10">
          Log in
        </Button>
      </form>
    </AuthFrame>
  );
}

const ROLES = [
  { id: "participant", label: "Participant", hint: "I'm taking part in a hackathon" },
  { id: "organizer", label: "Organizer", hint: "I'm running a hackathon" },
];

export function Signup() {
  const { user, ready, signup } = useAuth();
  const navigate = useNavigate();
  const [form, setForm] = useState({ name: "", email: "", password: "", role: "participant" });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  if (ready && user) return <Navigate to={homeFor(user)} replace />;
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });

  const submit = async (e) => {
    e.preventDefault();
    if (form.password.length < 6) return setError("Password must be at least 6 characters.");
    setBusy(true);
    setError("");
    try {
      const u = await signup(form);
      navigate(homeFor(u), { replace: true });
    } catch (err) {
      setError(errorText(err));
      setBusy(false);
    }
  };

  return (
    <AuthFrame
      title="Create your account"
      footer={
        <>
          Already have one?{" "}
          <Link to="/login" className="text-accent hover:underline">
            Log in
          </Link>
        </>
      }
    >
      <form onSubmit={submit} className="space-y-4">
        <fieldset>
          <legend className="text-[13px] font-medium mb-1.5">I am</legend>
          <div className="grid grid-cols-2 gap-2">
            {ROLES.map((r) => (
              <label
                key={r.id}
                className={`rounded-md border px-3 py-2.5 cursor-pointer ${
                  form.role === r.id ? "border-accent bg-accent-soft" : "border-line bg-card hover:border-ink/30"
                }`}
              >
                <input type="radio" name="role" value={r.id} checked={form.role === r.id} onChange={set("role")} className="sr-only" />
                <span className="block text-sm font-medium">{r.label}</span>
                <span className="block text-xs text-muted mt-0.5">{r.hint}</span>
              </label>
            ))}
          </div>
        </fieldset>
        <Field label="Full name">
          <Input autoComplete="name" required value={form.name} onChange={set("name")} />
        </Field>
        <Field label="Email">
          <Input type="email" autoComplete="email" required value={form.email} onChange={set("email")} />
        </Field>
        <Field label="Password" hint="At least 6 characters">
          <Input type="password" autoComplete="new-password" required value={form.password} onChange={set("password")} />
        </Field>
        <Notice tone="error">{error}</Notice>
        <Button type="submit" variant="primary" busy={busy} className="w-full h-10">
          Create account
        </Button>
      </form>
    </AuthFrame>
  );
}
