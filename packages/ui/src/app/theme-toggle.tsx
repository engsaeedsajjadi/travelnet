"use client";

import { Moon, Sun } from "lucide-react";
import { useEffect, useState } from "react";

/** Inline script for <head> to apply the stored theme before paint (no flash). */
export const themeInitScript = `try{var t=localStorage.getItem("tn-theme");if(t==="dark"||(!t&&matchMedia("(prefers-color-scheme: dark)").matches))document.documentElement.classList.add("dark")}catch(e){}`;

export function ThemeToggle() {
  const [dark, setDark] = useState(false);
  useEffect(() => setDark(document.documentElement.classList.contains("dark")), []);
  const toggle = () => {
    const next = !dark;
    document.documentElement.classList.toggle("dark", next);
    localStorage.setItem("tn-theme", next ? "dark" : "light");
    setDark(next);
  };
  return (
    <button
      type="button"
      onClick={toggle}
      aria-label={dark ? "حالت روشن" : "حالت تاریک"}
      className="text-fg-muted hover:bg-surface-muted hover:text-fg grid size-9 place-items-center rounded-md transition-colors"
    >
      {dark ? <Sun className="size-4" /> : <Moon className="size-4" />}
    </button>
  );
}
