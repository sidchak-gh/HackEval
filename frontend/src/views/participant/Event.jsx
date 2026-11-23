import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import useData from "@/lib/useData";
import { eventPhase, formatDay } from "@/lib/format";
import { KeyValues, Loading, Notice, Panel, Tabs, Tag } from "@/ui/kit";
import { PageTitle } from "@/ui/Layout";
import Leaderboard from "@/views/shared/Leaderboard";
import SubmitPanel from "./SubmitPanel";
import TeamPanel from "./TeamPanel";

export function EventOverview({ event }) {
  return (
    <div className="space-y-5">
      <Panel>
        <KeyValues
          items={[
            ["Event date", formatDay(event.date)],
            ["Registration closes", formatDay(event.registrationDeadline)],
            ["Prize", event.prize || "-"],
            ["Team size", `${event.minMembers}–${event.maxMembers}`],
            ["Teams", `${event.teamCount ?? 0} of ${event.maxTeams}`],
            ["Status", eventPhase(event)],
          ]}
        />
      </Panel>
      {event.description && (
        <Panel title="About">
          <p className="text-sm leading-relaxed whitespace-pre-line">{event.description}</p>
        </Panel>
      )}
      <Panel title="Rounds">
        <ol className="divide-y divide-line -my-2">
          {event.rounds.map((r, i) => (
            <li key={r.id} className="py-3 text-sm grid grid-cols-[32px_1fr] gap-x-2">
              <span className="font-mono text-faint">0{i + 1}</span>
              <div>
                <div className="font-medium">{r.label}</div>
                {r.description && <p className="text-muted mt-0.5 whitespace-pre-line">{r.description}</p>}
              </div>
            </li>
          ))}
        </ol>
      </Panel>
    </div>
  );
}

export default function ParticipantEvent() {
  const { id } = useParams();
  const event = useData(`/dev/events/${id}`);
  // Poll while something can change from another browser: a pending join
  // request, or (for leaders) incoming requests.
  const mine = useData(`/team/events/${id}/my-team`, {
    poll: 10000,
    shouldPoll: (d) => Boolean(d.pendingRequestTeamId || d.team),
  });
  // Poll while a teammate's submission is still being evaluated.
  const subs = useData(`/team/events/${id}/my-submissions`, {
    poll: 5000,
    shouldPoll: (d) => Object.values(d || {}).some((s) => s.status === "processing"),
  });
  const [picked, setTab] = useState(null);

  if (event.loading || mine.loading) return <Loading />;
  if (event.error) return <Notice tone="error">{event.error}</Notice>;

  const e = event.data;
  const team = mine.data?.team;
  const reloadAll = async () => {
    await Promise.all([mine.reload(), subs.reload(), event.reload()]);
  };
  // Until a tab is picked, open Submissions for team members and Team for everyone else.
  const tab = picked ?? (team ? "submit" : "team");
  const done = Object.values(subs.data || {}).filter((s) => s.status === "completed").length;

  return (
    <>
      <PageTitle
        eyebrow={
          <Link to="/events" className="hover:text-ink">
            ← Events
          </Link>
        }
        title={e.name}
        actions={team ? <Tag tone="accent">Team: {team.name}</Tag> : null}
      >
        {e.summary}
      </PageTitle>

      <Tabs
        value={tab}
        onChange={setTab}
        tabs={[
          { id: "overview", label: "Overview" },
          { id: "team", label: "Team" },
          { id: "submit", label: "Submissions", count: team ? `${done}/${e.rounds.length}` : null },
          { id: "leaderboard", label: "Leaderboard" },
        ]}
      />

      <div className="pt-6">
        {tab === "overview" && <EventOverview event={e} />}
        {tab === "team" && <TeamPanel event={e} mine={mine.data} reload={reloadAll} />}
        {tab === "submit" && <SubmitPanel event={e} mine={mine.data} subs={subs.data} reload={reloadAll} />}
        {tab === "leaderboard" && <Leaderboard url={`/team/events/${id}/leaderboard`} highlightTeamId={team?.id} />}
      </div>
    </>
  );
}
