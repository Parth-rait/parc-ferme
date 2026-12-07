export const CONTENT = {
  brand: "Parc Fermé",
  nav: [
    { label: "Main", href: "http://localhost:4173/" },
    { label: "World", href: "http://localhost:3000/" },
    { label: "Pit Wall", href: "http://localhost:5173/" },
    { label: "Halo Spark", href: "http://localhost:4173/lab.html" },
    { label: "Platform", href: "https://github.com/Parth-rait/parc-ferme/tree/main/platform" },
    { label: "Archive", href: "http://localhost:4173/#archive" },
    { label: "Runs", href: "https://github.com/Parth-rait/parc-ferme/tree/main/src/parc/runs" },
  ],
  headline: ["Season by", "season."],
  lead: "Pit Wall replays real Grand Prix weekends from 2022–2025: 2022–2024 tune; 2025 holds out. The World drives a separate simulated 2026 season. Halo Spark tests the models between them.",
  action: "Halo Spark runs GGV, QSS, ideal-driver and energy workflows; the shared platform keeps provenance attached. Lab strategy finalists return to the full-physics World for replay.",
  cta: "Explore the World",
  bottomLeft: "Scroll down for more",
  bottomRight: "2022–25 real · 2026 simulated",
} as const;
