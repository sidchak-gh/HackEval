import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import api, { errorText } from "@/utils/api";
import useData from "@/lib/useData";
import { formatWhen } from "@/lib/format";
import { Button, Empty, Input, Loading, Notice, Panel, Score, Tabs, Tag } from "@/ui/kit";
import { PageTitle } from "@/ui/Layout";
import Leaderboard from "@/views/shared/Leaderboard";
import SubmissionDetail from "@/views/shared/SubmissionDetail";
import { EventOverview } from "@/views/participant/Event";

const LABEL = { ppt: "Pitch deck", repo: "Code repository", viva: "AI viva" };

function Teams({ event, teams, reload }) {
  const [busy, setBusy] = useState(null);
  const [error, setError] = useState("");
  if (!teams.length) return <Empty title="No teams yet">Teams appear here as participants register.</Empty>;

  const remove = async (t) => {
    if (!window.confirm(`Remove team "${t.name}" and all its submissions? This can't be undone.`)) return;
    setBusy(t.id);
    setError("");
    try {
      await api.delete(`/org/events/${event.id}/teams/${t.id}`);
      await reload();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="space-y-3">
      <Notice tone="error">{error}</Notice>
      <div className="bg-card border border-line rounded-lg overflow-x-auto">
        <table className="w-full text-sm">
          <thead>
            <tr className="text-left text-xs text-muted border-b border-line">
              <th className="font-normal px-4 py-2.5">Team</th>
              <th className="font-normal px-4 py-2.5">Members</th>
              <th className="font-normal px-4 py-2.5 w-24" />
            </tr>
          </thead>
          <tbody>
            {teams.map((t) => (
              <tr key={t.id} className="border-b border-line last:border-0 align-top">
                <td className="px-4 py-3 font-medium">
                  {t.name}
                  {t.members.length < event.minMembers && (
                    <div className="mt-1">
                      <Tag tone="warn">Below minimum size</Tag>
                    </div>
                  )}
                </td>
                <td className="px-4 py-3">
                  <ul className="space-y-0.5">
                    {t.members.map((m) => (
                      <li key={m.userId}>
                        {m.name}
                        {m.isLeader && <span className="text-xs text-accent ml-1.5">leader</span>}
                        <span className="text-muted ml-2">{m.email}</span>
                      </li>
                    ))}
                  </ul>
                </td>
                <td className="px-4 py-3 text-right">
                  <Button variant="ghost" className="h-7 px-2" busy={busy === t.id} onClick={() => remove(t)}>
                    Remove
                  </Button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function ScoreOverride({ eventId, sub, onSaved }) {
  const [value, setValue] = useState(sub.manualScore ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const save = async (score) => {
    setBusy(true);
    setError("");
    try {
      const res = await api.patch(`/org/events/${eventId}/submissions/${sub.id}`, { score });
      setValue(res.data.manualScore ?? "");
      await onSaved();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };
  return (
    <form
      className="flex flex-wrap items-center gap-2 border-t border-line pt-4"
      onSubmit={(e) => {
        e.preventDefault();
        save(value === "" ? null : Number(value));
      }}
    >
      <span className="text-sm">Your score</span>
      <span className="w-24">
        <Input type="number" min={0} max={100} step="0.5" value={value} onChange={(e) => setValue(e.target.value)} placeholder="0–100" />
      </span>
      <Button type="submit" busy={busy}>
        Save
      </Button>
      {sub.manualScore !== null && (
        <Button variant="ghost" onClick={() => save(null)} disabled={busy}>
          Use automatic score
        </Button>
      )}
      <span className="text-xs text-muted">Replaces the automatic score on the leaderboard.</span>
      {error && <span className="text-xs text-danger w-full">{error}</span>}
    </form>
  );
}

function Submissions({ event, subs, reload }) {
  const [round, setRound] = useState("all");
  const [open, setOpen] = useState(null);
  const shown = subs.filter((s) => round === "all" || s.roundId === round);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap gap-2">
        {[{ id: "all", label: "All rounds" }, ...event.rounds].map((r) => (
          <button
            key={r.id}
            type="button"
            onClick={() => setRound(r.id)}
            className={`px-3 h-8 rounded-md text-sm border cursor-pointer ${round === r.id ? "border-ink bg-ink text-paper" : "border-line bg-card text-muted hover:text-ink"}`}
          >
            {r.label}
            <span className="ml-1.5 font-mono text-xs opacity-70">
              {r.id === "all" ? subs.length : subs.filter((s) => s.roundId === r.id).length}
            </span>
          </button>
        ))}
      </div>

      {!shown.length ? (
        <Empty title="Nothing submitted yet">Submissions appear here as soon as a team sends one.</Empty>
      ) : (
        <div className="bg-card border border-line rounded-lg divide-y divide-line">
          {shown.map((s) => (
            <div key={s.id}>
              <button
                type="button"
                onClick={() => setOpen(open === s.id ? null : s.id)}
                className="w-full grid grid-cols-[1fr_auto] sm:grid-cols-[1.4fr_1fr_1fr_auto] gap-3 items-center px-4 py-3 text-left text-sm hover:bg-paper/60 cursor-pointer"
              >
                <span className="font-medium">{s.teamName}</span>
                <span className="text-muted hidden sm:block">{LABEL[s.roundId]}</span>
                <span className="text-muted hidden sm:block text-xs">{formatWhen(s.submittedAt)}</span>
                <span className="flex items-center gap-2 justify-end">
                  {s.status === "processing" ? (
                    <Tag tone="warn">Evaluating</Tag>
                  ) : s.status === "error" ? (
                    <Tag tone="danger">Failed</Tag>
                  ) : (
                    <>
                      {s.manualScore !== null && <Tag>adjusted</Tag>}
                      <Score value={s.score} />
                    </>
                  )}
                  <span className="text-faint w-4 text-center">{open === s.id ? "−" : "+"}</span>
                </span>
              </button>
              {open === s.id && (
                <div className="px-4 pb-5 pt-1 space-y-4">
                  <SubmissionDetail sub={s} />
                  {s.status === "completed" && <ScoreOverride eventId={event.id} sub={s} onSaved={reload} />}
                </div>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

export default function OrganizerEvent() {
  const { id } = useParams();
  const navigate = useNavigate();
  const event = useData(`/org/events/${id}`);
  const teams = useData(`/org/events/${id}/teams`, { poll: 20000 });
  const subs = useData(`/org/events/${id}/submissions`, { poll: 10000 });
  const [tab, setTab] = useState("submissions");
  const [deleting, setDeleting] = useState(false);
  const [error, setError] = useState("");

  if (event.loading) return <Loading />;
  if (event.error) return <Notice tone="error">{event.error}</Notice>;
  const e = event.data;

  const reloadAll = async () => {
    await Promise.all([teams.reload(), subs.reload(), event.reload()]);
  };

  const deleteEvent = async () => {
    if (!window.confirm(`Delete "${e.name}" with all its teams and submissions? This can't be undone.`)) return;
    setDeleting(true);
    try {
      await api.delete(`/org/events/${id}`);
      navigate("/organizer", { replace: true });
    } catch (err) {
      setError(errorText(err));
      setDeleting(false);
    }
  };

  return (
    <>
      <PageTitle
        eyebrow={
          <Link to="/organizer" className="hover:text-ink">
            ← My events
          </Link>
        }
        title={e.name}
      >
        {e.summary}
      </PageTitle>

      <Tabs
        value={tab}
        onChange={setTab}
        tabs={[
          { id: "submissions", label: "Submissions", count: subs.data?.length },
          { id: "teams", label: "Teams", count: teams.data?.length },
          { id: "leaderboard", label: "Leaderboard" },
          { id: "overview", label: "Event details" },
        ]}
      />

      <div className="pt-6">
        {tab === "submissions" &&
          (subs.loading ? <Loading /> : subs.error ? <Notice tone="error">{subs.error}</Notice> : <Submissions event={e} subs={subs.data} reload={reloadAll} />)}
        {tab === "teams" &&
          (teams.loading ? <Loading /> : teams.error ? <Notice tone="error">{teams.error}</Notice> : <Teams event={e} teams={teams.data} reload={reloadAll} />)}
        {tab === "leaderboard" && <Leaderboard url={`/org/events/${id}/leaderboard`} />}
        {tab === "overview" && (
          <div className="space-y-5">
            <EventOverview event={e} />
            <Panel title="Delete event">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <p className="text-sm text-muted">Removes the event, its teams and every submission.</p>
                <Button variant="danger" busy={deleting} onClick={deleteEvent}>
                  Delete event
                </Button>
              </div>
              <Notice tone="error" className="mt-3">
                {error}
              </Notice>
            </Panel>
          </div>
        )}
      </div>
    </>
  );
}
