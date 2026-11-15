"use client";

import { MotionConfig } from "motion/react";

/** Honors prefers-reduced-motion for every motion component in the tree. */
export function MotionProvider({ children }: { children: React.ReactNode }) {
  return (
    <MotionConfig
      reducedMotion="user"
      transition={{ type: "spring", bounce: 0, duration: 0.35 }}
    >
      {children}
    </MotionConfig>
  );
}
