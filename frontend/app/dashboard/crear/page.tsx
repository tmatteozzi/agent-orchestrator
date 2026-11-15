import { BuilderChat } from "./builder-chat";

export default function CrearPage() {
  return (
    <article className="flex flex-col gap-6">
      <header className="flex flex-col gap-1">
        <p className="flow-gradient-text text-xs font-semibold">Crear con IA</p>
        <h1 className="text-display text-2xl font-semibold md:text-3xl">
          Armá tu orquestador conversando
        </h1>
        <p className="text-sm text-muted">
          Contale a la IA para qué lo querés. Te va a proponer qué especialistas conectar, con
          su rol y una skill de contexto, y lo aplicás al lienzo con un clic.
        </p>
      </header>
      <BuilderChat />
    </article>
  );
}
