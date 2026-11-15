import { Suspense } from "react";
import { getOrgContext } from "../data-actions";
import { ContextEditor } from "./context-editor";

async function ContextContent() {
  const res = await getOrgContext();
  if (!res.ok) {
    return (
      <div className="rounded-2xl bg-card p-6 shadow-sm ring-1 ring-hairline">
        <p role="alert" className="text-sm text-red-500">
          {res.error}
        </p>
      </div>
    );
  }
  return <ContextEditor initial={res.data} />;
}

function ContextSkeleton() {
  return (
    <div className="flex flex-col gap-3" aria-busy="true">
      {[0, 1, 2].map((i) => (
        <div
          key={i}
          className="h-28 rounded-2xl bg-black/10 motion-safe:animate-pulse dark:bg-white/10"
        />
      ))}
    </div>
  );
}

export default function ContextoPage() {
  return (
    <article className="flex flex-col gap-6">
      <header className="flex flex-col gap-1">
        <p className="flow-gradient-text text-xs font-semibold">Contexto</p>
        <h1 className="text-display text-2xl font-semibold md:text-3xl">
          Lo que tu organización ya sabe
        </h1>
        <p className="text-sm text-muted">
          Cada vez que un especialista resuelve una tarea, el orquestador guarda acá lo que se
          definió. En la próxima tarea, todos los nodos lo reciben como base, en cualquier chat.
          Podés corregirlo o completarlo cuando quieras.
        </p>
      </header>
      <Suspense fallback={<ContextSkeleton />}>
        <ContextContent />
      </Suspense>
    </article>
  );
}
