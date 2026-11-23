import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

/** Joins CSS class names; when two Tailwind classes conflict, the later one wins. */
export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}
