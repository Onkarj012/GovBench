import type { Estimate } from "@/lib/customs";

/** One line of the chart. */
export interface RangeRow {
  key: string;
  label: string;
  note: string;
  estimate: Estimate;
  highlight?: boolean;
}

/** Dots with their ranges on one shared scale. Every value is also printed as text. */
export default function RangeChart({
  title,
  caption,
  rows,
  ticks,
  format,
  reference,
  color = "var(--color-foreground)",
}: {
  title: string;
  caption: string;
  rows: RangeRow[];
  /** Axis marks. The first and last set the scale. */
  ticks: number[];
  format: (value: number) => string;
  /** Where to draw the comparison line. */
  reference?: number;
  color?: string;
}) {
  const min = ticks[0];
  const max = ticks[ticks.length - 1];
  const at = (value: number) => ((value - min) / (max - min)) * 100;

  return (
    <figure className="border border-border bg-card rounded-md p-4 sm:p-5 min-w-0">
      <figcaption className="mb-5">
        <h3 className="text-base font-semibold tracking-tight">{title}</h3>
        <p className="mt-1 text-sm text-muted-foreground leading-relaxed">{caption}</p>
      </figcaption>
      <ul className="space-y-4">
        {rows.map(({ key, label, note, estimate: { value, ci }, highlight }) => {
          const ink = highlight ? "var(--color-grade-d)" : color;
          return (
            <li key={key}>
              <div className="flex items-baseline justify-between gap-3 text-sm">
                <span>
                  {label} <span className="text-xs text-muted-foreground">{note}</span>
                </span>
                <span className="font-mono whitespace-nowrap">
                  {value === null ? "—" : format(value)}
                  {ci && (
                    <span className="ml-2 text-xs text-muted-foreground">
                      {format(ci[0])} to {format(ci[1])}
                    </span>
                  )}
                </span>
              </div>
              <div aria-hidden className="relative mt-1.5 mx-1.5 h-4">
                <div className="absolute inset-x-0 top-1/2 h-px bg-border" />
                {reference !== undefined && (
                  <div
                    className="absolute inset-y-0 w-px bg-muted-foreground"
                    style={{ left: `${at(reference)}%` }}
                  />
                )}
                {ci && (
                  <div
                    className="absolute top-1/2 h-1.5 -translate-y-1/2 rounded-full opacity-40"
                    style={{
                      left: `${at(ci[0])}%`,
                      width: `${at(ci[1]) - at(ci[0])}%`,
                      background: ink,
                    }}
                  />
                )}
                {value !== null && (
                  <div
                    className="absolute top-1/2 size-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full ring-2 ring-card"
                    style={{ left: `${at(value)}%`, background: ink }}
                  />
                )}
              </div>
            </li>
          );
        })}
      </ul>
      <div aria-hidden className="relative mt-2 mx-1.5 h-4 font-mono text-xs text-muted-foreground">
        {ticks.map((tick, i) => (
          <span
            key={tick}
            className={`absolute whitespace-nowrap ${
              i === 0 ? "" : i === ticks.length - 1 ? "-translate-x-full" : "-translate-x-1/2"
            }`}
            style={{ left: `${at(tick)}%` }}
          >
            {format(tick)}
          </span>
        ))}
      </div>
    </figure>
  );
}
