import React from "react";
import { createRoot } from "react-dom/client";
import "@fontsource/manrope/400.css";
import "@fontsource/manrope/500.css";
import "@fontsource/manrope/600.css";
import "@fontsource/manrope/700.css";
import "@fontsource/bricolage-grotesque/700.css";
import "@fontsource/bricolage-grotesque/800.css";
import "@fontsource/jetbrains-mono/400.css";
import "./styles.css";
import App from "./App.jsx";

// Thème choisi dans le menu du compte (sinon celui du système), posé avant le premier affichage.
try {
  const t = localStorage.getItem("tamtam:theme");
  if (t === "light" || t === "dark") document.documentElement.dataset.theme = t;
} catch {
  /* stockage indisponible : thème du système */
}

createRoot(document.getElementById("root")).render(<App />);
