import { Suspense } from "react";
import Link from "next/link";
import { IconAlertCircle, IconCircleCheck } from "@tabler/icons-react";
import { BackgroundBeams } from "@/components/ui/background-beams";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { login, signup } from "./actions";

async function Alerts({
  searchParams,
}: {
  searchParams: Promise<{ error?: string; message?: string }>;
}) {
  const { error, message } = await searchParams;
  return (
    <>
      {error && (
        <p
          role="alert"
          className="flex items-start gap-2 rounded-xl border border-foreground/30 bg-foreground/[0.04] px-3 py-2 text-sm font-medium text-foreground dark:bg-foreground/[0.06]"
        >
          <IconAlertCircle aria-hidden="true" size={18} stroke={1.75} className="mt-px shrink-0" />
          <span>{error}</span>
        </p>
      )}
      {message && (
        <p
          role="status"
          className="flex items-start gap-2 rounded-xl border border-hairline bg-card px-3 py-2 text-sm text-foreground"
        >
          <IconCircleCheck aria-hidden="true" size={18} stroke={1.75} className="mt-px shrink-0 text-muted" />
          <span>{message}</span>
        </p>
      )}
    </>
  );
}

const ring =
  "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent focus-visible:ring-offset-2 focus-visible:ring-offset-background";
const press = "transition-transform duration-100 active:scale-[0.97]";

export default function LoginPage({
  searchParams,
}: {
  searchParams: Promise<{ error?: string; message?: string }>;
}) {
  return (
    <main className="relative flex min-h-dvh flex-1 items-center justify-center overflow-hidden p-4">
      <BackgroundBeams className="opacity-60" />
      <form className="material-thin relative z-10 flex w-full max-w-sm flex-col gap-4 rounded-2xl p-8 shadow-xl shadow-black/5 ring-1 ring-hairline">
        <Link
          href="/"
          className={`-mt-2 w-fit rounded-md text-sm text-muted transition-colors hover:text-foreground ${ring}`}
        >
          ← Volver
        </Link>
        <div className="flex flex-col gap-1">
          <h1 className="text-display text-2xl font-semibold">
            Iniciar sesión
          </h1>
          <p className="text-sm text-muted">
            Ingresá o creá una cuenta para continuar.
          </p>
        </div>
        <Suspense>
          <Alerts searchParams={searchParams} />
        </Suspense>
        <div className="flex flex-col gap-2">
          <Label htmlFor="email">Email</Label>
          <Input
            id="email"
            name="email"
            type="email"
            required
            autoComplete="email"
            placeholder="nombre@ejemplo.com"
          />
        </div>
        <div className="flex flex-col gap-2">
          <Label htmlFor="password">Contraseña</Label>
          <Input
            id="password"
            name="password"
            type="password"
            required
            minLength={6}
            autoComplete="current-password"
          />
        </div>
        <div className="mt-2 flex flex-col gap-2">
          <button
            formAction={login}
            className={`h-10 rounded-xl bg-accent text-sm font-medium text-accent-foreground hover:opacity-90 ${press} ${ring}`}
          >
            Ingresar
          </button>
          <button
            formAction={signup}
            className={`h-10 rounded-xl bg-black/5 text-sm font-medium text-foreground hover:bg-black/10 dark:bg-white/10 dark:hover:bg-white/15 ${press} ${ring}`}
          >
            Registrarse
          </button>
        </div>
      </form>
    </main>
  );
}
