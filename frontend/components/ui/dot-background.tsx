import { cn } from "@/lib/utils";

/**
 * Aceternity UI "Background Dots Masked" (registry: @aceternity/dot-background-demo),
 * adapted to theme tokens. Static, CSS-only dot grid with a radial fade.
 * Place inside a positioned (`relative`) container; it fills it and sits behind content.
 */
export function DotBackground({ className }: { className?: string }) {
  return (
    <div
      aria-hidden="true"
      className={cn(
        "dot-background pointer-events-none absolute inset-0 -z-10 overflow-hidden",
        className,
      )}
    >
      <div className="absolute inset-0 [background-image:radial-gradient(var(--dot)_1px,transparent_1px)] [background-size:20px_20px]" />
      {/* Radial mask: dots visible in the center, fading into the page background at the edges */}
      <div className="absolute inset-0 bg-background [mask-image:radial-gradient(ellipse_at_center,transparent_20%,black)]" />
    </div>
  );
}
