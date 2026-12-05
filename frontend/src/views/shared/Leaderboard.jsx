import useData from "@/lib/useData";
import { Empty, Loading, Notice, Score } from "@/ui/kit";

/** Ranked table of teams. Refreshes every 20 s so new scores appear on their own. */
export default function Leaderboard({ url, highlightTeamId }) {
  const { data, error, loading } = useData(url, { poll: 20000 });

  if (loading) return <Loading />;
  if (error) return <Notice tone="error">{error}</Notice>;
  if (!data.rows.length) return <Empty title="No teams yet">The leaderboard fills in as teams register and submit.</Empty>;

  return (
    <div>
      <div className="bg-card border border-line rounded-lg overflow-x-auto">
        <table className="w-full text-sm">
          <thead>
            <tr className="text-left text-xs text-muted border-b border-line">
              <th className="font-normal px-4 py-2.5 w-14">#</th>
              <th className="font-normal px-4 py-2.5">Team</th>
              {data.rounds.map((r) => (
                <th key={r.id} className="font-normal px-4 py-2.5 text-right">
                  {r.label}
                </th>
              ))}
              <th className="font-normal px-4 py-2.5 text-right">Overall</th>
            </tr>
          </thead>
          <tbody>
            {data.rows.map((row) => (
              <tr
                key={row.teamId}
                className={`border-b border-line last:border-0 ${row.teamId === highlightTeamId ? "bg-accent-soft/60" : ""}`}
              >
                <td className="px-4 py-3 font-mono text-muted">{row.rank ?? "-"}</td>
                <td className="px-4 py-3 font-medium">
                  {row.teamName}
                  {row.teamId === highlightTeamId && <span className="ml-2 text-xs font-normal text-accent">your team</span>}
                </td>
                {data.rounds.map((r) => (
                  <td key={r.id} className="px-4 py-3 text-right">
                    <Score value={row.scores[r.id]} />
                  </td>
                ))}
                <td className="px-4 py-3 text-right font-semibold">
                  <Score value={row.total} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="text-xs text-muted mt-3">
        Overall is the average over all {data.rounds.length} round{data.rounds.length === 1 ? "" : "s"}. A round that
        hasn't been scored counts as 0. Organizer adjustments replace the automatic score.
      </p>
    </div>
  );
}
