import { useEffect, useState } from "react";
import { useReducedMotion } from "motion/react";
import { STAGES } from "@/config/site";

/** Moves the highlight through the five pipeline stages. It stays still for people who turned off animations. */
export function useStageCycle(paused = false, every = 2200) {
  const reduceMotion = useReducedMotion();
  const [active, setActive] = useState(2);

  useEffect(() => {
    if (paused || reduceMotion) return;
    const timer = setInterval(() => setActive((current) => (current + 1) % STAGES.length), every);
    return () => clearInterval(timer);
  }, [paused, reduceMotion, every]);

  return [active, setActive] as const;
}
