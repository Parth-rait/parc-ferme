import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { Cursor } from "./components/Cursor";
import { Hero } from "./components/Hero";
import "./styles/global.css";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <Hero />
    <Cursor />
  </StrictMode>,
);
