/**
 * What a card or a page draws until its first answer: gray blocks in the shape of what is coming (a
 * row of figures, a table, a chart), so the page reads as itself while it loads and moves less when the
 * answer lands. The one loading look in the console: every first load draws this (`cardWait.test.tsx`),
 * bar a table that keeps its own head (`SkeletonRows`).
 *
 * `page` is for a read that a whole tab waits on, and brings its own cards. `height` is a CSS length for
 * a card whose usual height is known; a chart fills it.
 */
export type WaitShape = "lines" | "tiles" | "table" | "chart" | "page";

const COLS = [34, 12, 10, 14, 14];

function Bar({ width, height }: { width: string; height?: string }) {
  return <span className="skeleton" style={{ width, height: height ?? "0.8rem" }} />;
}

function Lines({ n }: { n: number }) {
  return (
    <div className="wait-lines">
      {Array.from({ length: n }, (_, i) => (
        <Bar key={i} width={`${String(i === n - 1 ? 38 : 88 - ((i * 13) % 24))}%`} />
      ))}
    </div>
  );
}

function Tiles() {
  return (
    <div className="wait-tiles">
      {[62, 48, 56, 44, 60, 50].map((w, i) => (
        <div key={i}>
          <Bar width={`${String(w)}%`} height="0.6rem" />
          <Bar width={`${String(w - 14)}%`} height="1.1rem" />
        </div>
      ))}
    </div>
  );
}

function Table({ rows }: { rows: number }) {
  return (
    <div className="wait-table">
      {Array.from({ length: rows }, (_, r) => (
        <div key={r}>
          {COLS.map((w, c) => (
            <Bar key={c} width={`${String(w - ((r + c) % 3) * (w / 10))}%`} />
          ))}
        </div>
      ))}
    </div>
  );
}

function Chart({ height }: { height: string }) {
  return <span className="skeleton wait-chart" style={{ height }} />;
}

function Shape({ shape, rows, height }: { shape: WaitShape; rows: number; height?: string }) {
  switch (shape) {
    case "tiles":
      return <Tiles />;
    case "table":
      return <Table rows={rows} />;
    case "chart":
      return <Chart height={height ?? "13rem"} />;
    case "lines":
      return <Lines n={rows} />;
    case "page":
      return (
        <div className="wait-page">
          <div className="card">
            <Tiles />
          </div>
          <div className="card">
            <Table rows={6} />
          </div>
          <div className="card">
            <Chart height="13rem" />
          </div>
        </div>
      );
  }
}

export function CardWait({ shape = "lines", rows, height }: { shape?: WaitShape; rows?: number; height?: string }) {
  return (
    <div className="wait" style={height === undefined ? undefined : { minHeight: height }}>
      <span className="visually-hidden">loading</span>
      <div aria-hidden="true">
        <Shape shape={shape} rows={rows ?? (shape === "lines" ? 3 : 5)} height={height} />
      </div>
    </div>
  );
}
