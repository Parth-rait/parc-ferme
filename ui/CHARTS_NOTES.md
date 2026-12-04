# Pace against tyre age: options considered
1. One scatter, every dot coloured by car (the old chart): 20 colours and three shapes at once, no way to see one car's stint. Rejected.
2. One scatter, colour by compound, one line per stint: right idea, but soft, medium and hard lines overlap on one x axis and 20 cars turn it to spaghetti.
3. **Chosen: small multiples.** One panel per compound present (soft, medium, hard), same lap-time axis in all, one thin grey line per stint with dots filled in the compound colour.
4. The pinned car's stints are thick, in its own car colour, labelled with its code, drawn last, so "how did my car's tyres go off" is one glance. Hover gives car, lap, age and time.
5. Axis titles are plain words: "Tyre age (laps)" and "Lap time (s)". Tyre age is the API's INFERRED figure; its caveat and the clean-laps caveat stay in the panel footer.
6. Fuel: the API does not say the times are fuel-corrected, so the chart does not claim it and does not correct anything (invariant 1).
7. Plotly 3D scatter (age x lap x time) considered and not used: the basic Plotly bundle has no 3D traces (the full one is several MB more), points hide behind each other, it cannot be read from a screenshot or a printout, and lap is already tied to age within a stint, so the third axis adds almost no information.
8. Compound colours follow the standard tyre colours (soft red, medium yellow, hard white, intermediate green, wet blue); every mark has a dark outline so white is visible on any page background.
9. A later step could add a trend line per stint, but that would be a number computed in the browser, so it would have to come from the API.
