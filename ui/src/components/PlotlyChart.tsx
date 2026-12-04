import type { Layout, PlotData } from "plotly.js";
import Plotly from "plotly.js-basic-dist-min";
import createPlotlyComponent from "react-plotly.js/factory";

// The basic bundle has scatter and bar traces, which is all the dashboard draws.
const Plot = createPlotlyComponent(Plotly);

export function PlotlyChart(props: {
  data: Partial<PlotData>[];
  layout: Partial<Layout>;
  height: number;
  testId?: string;
  /** Stays the same across laps, so a redraw swaps the data and keeps the view (Plotly's uirevision). */
  revision?: string;
}) {
  return (
    <div data-testid={props.testId} className="chart" style={{ minHeight: props.height }}>
      <Plot
        data={props.data}
        layout={{ uirevision: props.revision ?? props.testId ?? "chart", ...props.layout, height: props.height }}
        config={{ displayModeBar: false, responsive: true, staticPlot: false }}
        useResizeHandler
        style={{ width: "100%", height: props.height }}
      />
    </div>
  );
}
