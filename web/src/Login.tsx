import { ArrowRight } from "lucide-react";
import { type FormEvent, useState } from "react";
import { signIn } from "./api";
import { useAction } from "./hooks";
import { Logo } from "./Logo";
import { Silk } from "./Silk";

export function Login({ onDone }: { onDone: () => void }) {
  const [name, setName] = useState("admin");
  const [password, setPassword] = useState("");
  const { busy, error, act } = useAction();
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (await act(() => signIn(name, password))) onDone();
  };
  return (
    <main className="login">
      <Silk />
      <form onSubmit={submit} className="login-card">
        <Logo />
        <h1>Welcome back</h1>
        <label htmlFor="name">
          Name
          <input
            id="name"
            autoComplete="username"
            value={name}
            onChange={(e) => setName(e.target.value)}
            required
          />
        </label>
        <label htmlFor="password">
          Password
          <input
            id="password"
            type="password"
            autoComplete="current-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            required
            autoFocus
          />
        </label>
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        <button className="primary" disabled={busy}>
          Sign in <ArrowRight />
        </button>
        <p className="hint">The password is CHAINLIT_PASSWORD in the .env file.</p>
      </form>
    </main>
  );
}
