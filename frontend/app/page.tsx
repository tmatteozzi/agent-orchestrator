import Link from "next/link";
import { BackgroundBeams } from "@/components/ui/background-beams";
import { HeroContent } from "./hero-content";

export default function Home() {
  return (
    <main className="relative flex min-h-dvh flex-1 items-center justify-center overflow-hidden px-4">
      <BackgroundBeams />
      <HeroContent>
        <h1 className="text-display text-5xl font-semibold md:text-7xl">
          Tu espacio, en orden.
        </h1>
        <p className="max-w-xl text-lg leading-relaxed text-muted md:text-xl">
          Un lugar simple y tranquilo para gestionar tu cuenta y tu perfil,
          con todo al alcance de un vistazo.
        </p>
        <Link
          href="/login"
          className="mt-2 rounded-full bg-foreground px-6 py-3 text-base font-medium text-background transition-[opacity,transform] duration-100 hover:opacity-85 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent focus-visible:ring-offset-2 focus-visible:ring-offset-background active:scale-[0.97]"
        >
          Iniciar sesión o registrarse
        </Link>
      </HeroContent>
    </main>
  );
}
