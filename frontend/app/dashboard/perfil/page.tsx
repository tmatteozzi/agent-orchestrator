import { Suspense } from "react";
import { getCurrentUser } from "@/lib/session";

async function Email() {
  const email = (await getCurrentUser())?.email;
  return (
    <>
      <div
        aria-hidden="true"
        className="flex size-14 shrink-0 items-center justify-center rounded-full bg-accent text-xl font-semibold text-accent-foreground"
      >
        {(email?.[0] ?? "?").toUpperCase()}
      </div>
      <div className="flex min-w-0 flex-col gap-0.5">
        <span className="text-xs text-muted">Correo electrónico</span>
        <span className="truncate font-medium">{email ?? "—"}</span>
      </div>
    </>
  );
}

function EmailSkeleton() {
  return (
    <>
      <div className="size-14 shrink-0 rounded-full bg-black/10 motion-safe:animate-pulse dark:bg-white/10" />
      <div className="flex flex-col gap-2">
        <div className="h-3 w-28 rounded bg-black/10 motion-safe:animate-pulse dark:bg-white/10" />
        <div className="h-4 w-48 rounded bg-black/10 motion-safe:animate-pulse dark:bg-white/10" />
      </div>
    </>
  );
}

export default function PerfilPage() {
  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-col gap-1">
        <h1 className="text-display text-3xl font-semibold md:text-4xl">
          Perfil
        </h1>
        <p className="text-muted">Los datos de tu cuenta.</p>
      </div>
      <div className="flex max-w-lg items-center gap-4 rounded-2xl bg-card p-6 shadow-sm ring-1 ring-hairline">
        <Suspense fallback={<EmailSkeleton />}>
          <Email />
        </Suspense>
      </div>
    </div>
  );
}
