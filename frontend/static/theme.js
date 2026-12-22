"use strict";

// Runs before the page is drawn, so a dark page never flashes white first.
try {
  const saved = localStorage.getItem("theme");
  if (saved === "dark" || saved === "light") document.documentElement.dataset.theme = saved;
} catch {
  // Without storage, the page follows the setting of the computer.
}
