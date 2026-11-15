import type { NodeColor } from "./data-types";

/** Node accent colors (literal class strings so Tailwind detects them). */
export const COLOR_STYLES: Record<
  NodeColor,
  { label: string; bar: string; icon: string }
> = {
  red: { label: "Rojo", bar: "bg-red-500", icon: "text-red-500 bg-red-500/15" },
  orange: {
    label: "Naranja",
    bar: "bg-orange-500",
    icon: "text-orange-500 bg-orange-500/15",
  },
  yellow: {
    label: "Amarillo",
    bar: "bg-amber-400",
    icon: "text-amber-500 bg-amber-400/15",
  },
  green: {
    label: "Verde",
    bar: "bg-green-500",
    icon: "text-green-500 bg-green-500/15",
  },
  teal: {
    label: "Turquesa",
    bar: "bg-teal-500",
    icon: "text-teal-500 bg-teal-500/15",
  },
  blue: {
    label: "Azul",
    bar: "bg-blue-500",
    icon: "text-blue-500 bg-blue-500/15",
  },
  purple: {
    label: "Violeta",
    bar: "bg-purple-500",
    icon: "text-purple-500 bg-purple-500/15",
  },
  pink: {
    label: "Rosa",
    bar: "bg-pink-500",
    icon: "text-pink-500 bg-pink-500/15",
  },
};
