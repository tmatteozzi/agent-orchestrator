"use client";

import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { useCallback, useEffect, useRef, useState } from "react";
import { cn } from "@/lib/utils";

type Particle = { x: number; y: number; r: number; color: string };

const CANVAS_SIZE = 800;
const ROTATE_MS = 3000;

export function PlaceholdersAndVanishInput({
  placeholders,
  onSubmit,
  onChange,
  disabled = false,
  className,
  ariaLabel = "Mensaje para el orquestador",
}: {
  placeholders: string[];
  onSubmit: (value: string) => void;
  onChange?: (value: string) => void;
  disabled?: boolean;
  className?: string;
  ariaLabel?: string;
}) {
  const reduceMotion = useReducedMotion();
  const [currentPlaceholder, setCurrentPlaceholder] = useState(0);
  const [value, setValue] = useState("");
  const [animating, setAnimating] = useState(false);

  const canvasRef = useRef<HTMLCanvasElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const particlesRef = useRef<Particle[]>([]);
  const rafRef = useRef<number | null>(null);

  const count = placeholders.length;

  // Placeholder rotation: paused while the tab is hidden, no leaks.
  useEffect(() => {
    if (count <= 1) return;
    let id: ReturnType<typeof setInterval> | null = null;
    const start = () => {
      if (id !== null) return;
      id = setInterval(() => {
        setCurrentPlaceholder((prev) => (prev + 1) % count);
      }, ROTATE_MS);
    };
    const stop = () => {
      if (id === null) return;
      clearInterval(id);
      id = null;
    };
    const onVisibility = () => {
      if (document.visibilityState === "visible") start();
      else stop();
    };
    if (document.visibilityState === "visible") start();
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      stop();
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [count]);

  // Cancel any running animation frame on unmount.
  useEffect(() => {
    return () => {
      if (rafRef.current !== null) cancelAnimationFrame(rafRef.current);
    };
  }, []);

  const draw = useCallback((text: string) => {
    const input = inputRef.current;
    const canvas = canvasRef.current;
    if (!input || !canvas) return;
    const ctx = canvas.getContext("2d", { willReadFrequently: true });
    if (!ctx) return;

    canvas.width = CANVAS_SIZE;
    canvas.height = CANVAS_SIZE;
    ctx.clearRect(0, 0, CANVAS_SIZE, CANVAS_SIZE);
    const styles = getComputedStyle(input);
    const fontSize = parseFloat(styles.getPropertyValue("font-size"));
    ctx.font = `${fontSize * 2}px ${styles.fontFamily}`;
    ctx.fillStyle = styles.color;
    ctx.fillText(text, 16, 40);

    const pixelData = ctx.getImageData(0, 0, CANVAS_SIZE, CANVAS_SIZE).data;
    const particles: Particle[] = [];
    for (let y = 0; y < CANVAS_SIZE; y++) {
      const row = 4 * y * CANVAS_SIZE;
      for (let x = 0; x < CANVAS_SIZE; x++) {
        const e = row + 4 * x;
        if (pixelData[e + 3] !== 0) {
          particles.push({
            x,
            y,
            r: 1,
            color: `rgba(${pixelData[e]}, ${pixelData[e + 1]}, ${pixelData[e + 2]}, ${pixelData[e + 3] / 255})`,
          });
        }
      }
    }
    particlesRef.current = particles;
  }, []);

  const animate = useCallback((start: number) => {
    const frame = (pos: number) => {
      rafRef.current = requestAnimationFrame(() => {
        const next: Particle[] = [];
        for (const p of particlesRef.current) {
          if (p.x < pos) {
            next.push(p);
          } else {
            if (p.r <= 0) continue;
            p.x += Math.random() > 0.5 ? 1 : -1;
            p.y += Math.random() > 0.5 ? 1 : -1;
            p.r -= 0.05 * Math.random();
            next.push(p);
          }
        }
        particlesRef.current = next;
        const ctx = canvasRef.current?.getContext("2d");
        if (ctx) {
          ctx.clearRect(pos, 0, CANVAS_SIZE, CANVAS_SIZE);
          for (const p of next) {
            if (p.x > pos) {
              ctx.beginPath();
              ctx.rect(p.x, p.y, p.r, p.r);
              ctx.fillStyle = p.color;
              ctx.strokeStyle = p.color;
              ctx.stroke();
            }
          }
        }
        if (next.length > 0) {
          frame(pos - 8);
        } else {
          rafRef.current = null;
          setValue("");
          setAnimating(false);
        }
      });
    };
    frame(start);
  }, []);

  const handleSubmit = (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    if (disabled || animating) return;
    const trimmed = value.trim();
    if (!trimmed) return;

    onSubmit(trimmed);

    if (reduceMotion) {
      setValue("");
      return;
    }
    draw(value);
    if (particlesRef.current.length === 0) {
      setValue("");
      return;
    }
    setAnimating(true);
    const maxX = particlesRef.current.reduce(
      (prev, p) => (p.x > prev ? p.x : prev),
      0,
    );
    animate(maxX);
  };

  const canSend = !!value.trim() && !disabled && !animating;

  return (
    <form
      className={cn(
        "material-thin border border-hairline shadow-input relative mx-auto h-12 w-full max-w-xl overflow-hidden rounded-full transition duration-200 focus-within:ring-2 focus-within:ring-accent/40",
        className,
      )}
      onSubmit={handleSubmit}
    >
      <canvas
        aria-hidden="true"
        className={cn(
          "pointer-events-none absolute top-[20%] left-2 origin-top-left scale-50 sm:left-3",
          animating ? "opacity-100" : "opacity-0",
        )}
        ref={canvasRef}
      />
      <input
        ref={inputRef}
        type="text"
        value={value}
        aria-label={ariaLabel}
        autoComplete="off"
        enterKeyHint="send"
        disabled={disabled}
        onChange={(e) => {
          if (animating) return;
          setValue(e.target.value);
          onChange?.(e.target.value);
        }}
        className={cn(
          "relative z-50 h-full w-full rounded-full border-none bg-transparent pr-14 pl-4 text-base text-foreground focus:ring-0 focus:outline-none sm:pl-5",
          animating && "text-transparent",
        )}
      />

      <button
        type="submit"
        aria-label="Enviar"
        disabled={!canSend}
        className="absolute top-1/2 right-2 z-50 grid size-8 -translate-y-1/2 place-items-center rounded-full bg-accent text-accent-foreground transition duration-200 focus-visible:ring-2 focus-visible:ring-accent focus-visible:outline-none active:scale-[0.97] disabled:bg-foreground/10 disabled:text-muted"
      >
        <svg
          xmlns="http://www.w3.org/2000/svg"
          width="24"
          height="24"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
          strokeLinecap="round"
          strokeLinejoin="round"
          className="block size-4"
          aria-hidden="true"
        >
          {/* Full arrow always drawn: its bounds (x 5–19, y 6–18) are centered
              in the 24×24 viewBox, so it sits dead-center in the button. The
              original half-hidden shaft left only the chevron, off to the right. */}
          <path d="M5 12h14" />
          <path d="M13 18l6 -6" />
          <path d="M13 6l6 6" />
        </svg>
      </button>

      <div className="pointer-events-none absolute inset-0 flex items-center rounded-full">
        <AnimatePresence mode="wait">
          {!value && count > 0 && (
            <motion.p
              key={`placeholder-${currentPlaceholder}`}
              initial={reduceMotion ? { opacity: 0 } : { y: 5, opacity: 0 }}
              animate={reduceMotion ? { opacity: 1 } : { y: 0, opacity: 1 }}
              exit={reduceMotion ? { opacity: 0 } : { y: -15, opacity: 0 }}
              transition={{ duration: 0.3, ease: "linear" }}
              className="w-[calc(100%-4rem)] truncate pl-4 text-left text-base font-normal text-muted sm:pl-5"
            >
              {placeholders[currentPlaceholder % count]}
            </motion.p>
          )}
        </AnimatePresence>
      </div>
    </form>
  );
}
