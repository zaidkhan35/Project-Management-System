import { useState } from "react";
import { useForm } from "react-hook-form";
import { ArrowRight, Eye, EyeOff, Orbit } from "lucide-react";
import { request } from "../services/api";
import { errorText } from "../lib/utils";
import { Spinner } from "../components/ui";
const bootstrap = (() => {
  const u = new URL(location.href);
  const token =
    new URLSearchParams(u.hash.slice(1)).get("token") ??
    u.searchParams.get("token") ??
    "";
  const mode = u.pathname.includes("accept-invitation")
    ? "invite"
    : /reset-password|password-reset/.test(u.pathname)
      ? "reset"
      : "login";
  if (token) {
    u.hash = "";
    u.searchParams.delete("token");
    history.replaceState({}, "", u.pathname + u.search);
  }
  return { token, mode };
})();
export const hasAuthLink = bootstrap.mode !== "login";
export default function Auth({ done }: { done: () => void }) {
  const [mode, setMode] = useState(bootstrap.mode),
    [busy, setBusy] = useState(false),
    [show, setShow] = useState(false),
    [error, setError] = useState(""),
    [notice, setNotice] = useState("");
  const form = useForm({
    defaultValues: {
      email: "",
      password: "",
      confirm: "",
      token: bootstrap.token,
    },
    mode: "onChange",
  });
  const newPassword = mode === "invite" || mode === "reset";
  const values = form.watch();
  const valid =
    mode === "forgot"
      ? /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(values.email)
      : newPassword
        ? values.token.length > 0 &&
          values.password.length >= 15 &&
          values.password.length <= 128 &&
          values.password === values.confirm
        : values.email.length > 0 && values.password.length > 0;
  async function submit() {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const result = await request(
        mode === "login"
          ? "/auth/login"
          : mode === "forgot"
            ? "/auth/password-reset/request"
            : mode === "reset"
              ? "/auth/password-reset/confirm"
              : "/auth/accept-invitation",
        "POST",
        mode === "login"
          ? { email: values.email.trim(), password: values.password }
          : mode === "forgot"
            ? { email: values.email.trim() }
            : mode === "reset"
              ? { token: values.token, new_password: values.password }
              : { token: values.token, password: values.password },
      );
      if (mode === "login") done();
      else {
        setNotice(result.message ?? "Completed. You can now sign in.");
        if (newPassword) {
          setMode("login");
          form.reset({ ...values, password: "", confirm: "", token: "" });
        }
      }
    } catch (e) {
      setError(errorText(e));
      form.setValue("password", "");
      form.setValue("confirm", "");
    } finally {
      setBusy(false);
    }
  }
  return (
    <main className="auth-page">
      <section className="auth-story">
        <div className="wordmark">
          <span>
            <Orbit size={25} />
          </span>
          orbit<small>OFFICE PMS</small>
        </div>
        <div>
          <span className="eyebrow">A shared space for good work</span>
          <h1>
            Less searching.
            <br />
            More <em>moving forward.</em>
          </h1>
          <p>Bring your team, projects, and daily progress into focus.</p>
          <div className="auth-art">
            <div className="art-line" />
            <div className="art-card">
              <small>Website experience</small>
              <strong>One step closer.</strong>
              <progress value={72} max={100} />
              <span>
                72% complete <b>↗</b>
              </span>
            </div>
            <div className="art-chip">✓ A little progress, every day</div>
          </div>
        </div>
        <small>Built for your team. Designed for clarity.</small>
      </section>
      <section className="auth-panel">
        <span className="eyebrow">WELCOME TO YOUR WORKSPACE</span>
        <h1>
          {mode === "login"
            ? "Welcome back"
            : mode === "forgot"
              ? "Reset your password"
              : mode === "invite"
                ? "Join your team"
                : "Choose a new password"}
        </h1>
        <p>
          {mode === "login"
            ? "Sign in to pick up where you left off."
            : "Use the email or token associated with your account."}
        </p>
        <form onSubmit={form.handleSubmit(submit)}>
          <fieldset disabled={busy}>
            {(mode === "login" || mode === "forgot") && (
              <label className="field">
                Email address
                <input
                  type="email"
                  autoComplete="username"
                  required
                  {...form.register("email")}
                />
              </label>
            )}
            {newPassword && (
              <label className="field">
                Secure token
                <input
                  autoComplete="off"
                  type="password"
                  required
                  {...form.register("token")}
                />
                <small>Filled automatically from your email link.</small>
              </label>
            )}
            {mode !== "forgot" && (
              <label className="field">
                Password
                <div className="password-input">
                  <input
                    type={show ? "text" : "password"}
                    minLength={newPassword ? 15 : undefined}
                    maxLength={128}
                    autoComplete={
                      newPassword ? "new-password" : "current-password"
                    }
                    required
                    {...form.register("password")}
                  />
                  <button
                    type="button"
                    aria-label={show ? "Hide password" : "Show password"}
                    onClick={() => setShow(!show)}
                  >
                    {show ? <EyeOff size={17} /> : <Eye size={17} />}
                  </button>
                </div>
                {newPassword && (
                  <small>15–128 characters. Spaces are preserved.</small>
                )}
              </label>
            )}
            {newPassword && (
              <label className="field">
                Confirm password
                <input
                  type={show ? "text" : "password"}
                  autoComplete="new-password"
                  {...form.register("confirm")}
                />
                {values.confirm && values.confirm !== values.password && (
                  <small className="field-error">Passwords do not match.</small>
                )}
              </label>
            )}
            {error && (
              <p className="field-error" role="alert">
                {error}
              </p>
            )}
            {notice && (
              <p className="notice" role="status">
                {notice}
              </p>
            )}
            <button className="button primary full" disabled={busy || !valid}>
              {busy ? <Spinner /> : <ArrowRight size={17} />}{" "}
              {mode === "login"
                ? "Sign in"
                : mode === "forgot"
                  ? "Send reset link"
                  : "Save password"}
            </button>
          </fieldset>
        </form>
        <div className="auth-links">
          {mode !== "login" && (
            <button
              className="text-button"
              onClick={() => {
                setMode("login");
                setError("");
              }}
            >
              Back to sign in
            </button>
          )}
          {mode === "login" && (
            <button
              className="text-button"
              onClick={() => {
                setMode("forgot");
                setError("");
              }}
            >
              Forgot password?
            </button>
          )}
        </div>
        <small>Need an account? Ask your manager for an invitation.</small>
      </section>
    </main>
  );
}
