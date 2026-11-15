"use client";
import { motion } from "motion/react";

export function HeroContent({ children }: { children: React.ReactNode }) {
  return (
    <motion.div
      initial={{ opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ type: "spring", bounce: 0, duration: 0.6 }}
      className="relative z-10 flex flex-col items-center gap-6 text-center"
    >
      {children}
    </motion.div>
  );
}
