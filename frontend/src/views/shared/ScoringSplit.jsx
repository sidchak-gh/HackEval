import { formatScore } from "@/lib/format";

function pct(weight) {
  return `${Math.round((weight || 0) * 100)}%`;
}

function Row({ label, detail, score }) {
  return (
    <li className="flex items-baseline justify-between gap-4 px-4 py-2 text-sm">
      <span className="min-w-0">
        {label}
        {detail && <span className="text-muted"> · {detail}</span>}
      </span>
      <span className="font-mono text-xs whitespace-nowrap">{score === null || score === undefined ? "n/a" : formatScore(score)}</span>
    </li>
  );
}

/** Shows which part of a score was measured by code and which part came from the AI. */
export default function ScoringSplit({ scoring }) {
  if (!scoring?.measured) return null;
  const { measured, ai, flags } = scoring;
  const groups = [];
  for (const c of measured.checks || []) {
    const name = c.group || "";
    let g = groups.find((x) => x.name === name);
    if (!g) groups.push((g = { name, checks: [] }));
    g.checks.push(c);
  }

  return (
    <div>
      <h4 className="text-xs font-medium text-muted mb-2">How this score was made</h4>
      <div className="border border-line rounded-md overflow-hidden">
        <div className="flex items-baseline justify-between px-4 py-2.5 bg-paper/60 border-b border-line">
          <span className="text-sm font-medium">
            Measured by code <span className="text-muted font-normal">· {pct(measured.weight)} of the score</span>
          </span>
          <span className="font-mono text-sm">{formatScore(measured.score)}</span>
        </div>
        {groups.map((g) => (
          <div key={g.name || "checks"}>
            {g.name && <p className="px-4 pt-2.5 text-xs text-faint uppercase tracking-wide">{g.name}</p>}
            <ul className="divide-y divide-line/60">
              {g.checks.map((c) => (
                <Row key={c.label} label={c.label} detail={c.detail} score={c.score} />
              ))}
            </ul>
          </div>
        ))}

        <div className="flex items-baseline justify-between px-4 py-2.5 bg-paper/60 border-y border-line mt-1">
          <span className="text-sm font-medium">
            AI judgement <span className="text-muted font-normal">· {pct(ai?.weight)} of the score</span>
          </span>
          <span className="font-mono text-sm">{formatScore(ai?.score)}</span>
        </div>
        <ul className="divide-y divide-line/60">
          {(ai?.parts || []).map((p) => (
            <Row key={p.label} label={p.label} score={p.score} />
          ))}
        </ul>
      </div>

      {flags?.length > 0 && (
        <ul className="mt-3 space-y-1 text-sm text-warn">
          {flags.map((f) => (
            <li key={f}>⚠ {f}</li>
          ))}
        </ul>
      )}
    </div>
  );
}
