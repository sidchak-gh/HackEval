import { useState } from "react";
import api, { errorText } from "@/utils/api";
import useData from "@/lib/useData";
import { useAuth } from "@/lib/session";
import { Button, Empty, Field, Input, Loading, Notice, Panel, Tag } from "@/ui/kit";

/** Runs an API action, shows its error, then refreshes the page's data. */
function useAction(onDone) {
  const [busy, setBusy] = useState(null);
  const [error, setError] = useState("");
  const run = async (key, fn) => {
    setBusy(key);
    setError("");
    try {
      await fn();
      await onDone?.();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(null);
    }
  };
  return { busy, error, run };
}

function MyTeam({ event, team, reload }) {
  const { user } = useAuth();
  const isLeader = team.leaderId === user.id;
  const base = `/team/events/${event.id}/teams/${team.id}`;
  const { busy, error, run } = useAction(reload);
  const short = team.members.length < event.minMembers;

  return (
    <div className="space-y-5">
      <Panel
        title={team.name}
        actions={
          isLeader ? (
            <Button
              variant="danger"
              busy={busy === "delete"}
              onClick={() =>
                window.confirm("Delete this team and everything it has submitted? This can't be undone.") &&
                run("delete", () => api.delete(base))
              }
            >
              Delete team
            </Button>
          ) : (
            <Button
              variant="danger"
              busy={busy === "leave"}
              onClick={() => window.confirm("Leave this team?") && run("leave", () => api.post(`${base}/leave`))}
            >
              Leave team
            </Button>
          )
        }
      >
        <ul className="divide-y divide-line -my-2">
          {team.members.map((m) => (
            <li key={m.userId} className="py-2.5 flex items-center gap-3 text-sm">
              <span className="font-medium">{m.name}</span>
              {m.isLeader && <Tag tone="accent">Leader</Tag>}
              {m.userId === user.id && <span className="text-xs text-faint">you</span>}
              <span className="text-muted ml-auto hidden sm:block">{m.email}</span>
              {isLeader && !m.isLeader && (
                <Button
                  variant="ghost"
                  className="h-7 px-2"
                  busy={busy === m.userId}
                  onClick={() =>
                    window.confirm(`Remove ${m.name} from the team?`) &&
                    run(m.userId, () => api.post(`${base}/members/${m.userId}/remove`))
                  }
                >
                  Remove
                </Button>
              )}
            </li>
          ))}
        </ul>
        <p className="text-xs text-muted mt-4">
          {team.members.length} of {event.maxMembers} members.
          {short && ` Teams need at least ${event.minMembers}.`}
          {!isLeader && " Only the leader can accept new members."}
        </p>
      </Panel>

      {isLeader && (
        <Panel title={`Join requests${team.requests?.length ? ` (${team.requests.length})` : ""}`}>
          {team.requests?.length ? (
            <ul className="divide-y divide-line -my-2">
              {team.requests.map((r) => (
                <li key={r.id} className="py-2.5 flex flex-wrap items-center gap-3 text-sm">
                  <span className="font-medium">{r.name}</span>
                  <span className="text-muted">{r.email}</span>
                  <span className="ml-auto flex gap-2">
                    <Button
                      variant="primary"
                      className="h-8"
                      busy={busy === `a${r.id}`}
                      onClick={() => run(`a${r.id}`, () => api.post(`${base}/requests/${r.id}/accept`))}
                    >
                      Accept
                    </Button>
                    <Button
                      className="h-8"
                      busy={busy === `r${r.id}`}
                      onClick={() => run(`r${r.id}`, () => api.post(`${base}/requests/${r.id}/reject`))}
                    >
                      Decline
                    </Button>
                  </span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-sm text-muted">
              No requests right now. Others can find <strong className="text-ink">{team.name}</strong> on this
              event's Team tab and ask to join.
            </p>
          )}
        </Panel>
      )}
      <Notice tone="error">{error}</Notice>
    </div>
  );
}

function FindTeam({ event, pendingTeamId, reload }) {
  const open = useData(`/team/events/${event.id}/teams/open`, { poll: 15000 });
  const [name, setName] = useState("");
  const { busy, error, run } = useAction(async () => {
    await reload();
    await open.reload();
  });

  if (!event.registrationOpen) {
    return <Notice tone="warn">Registration closed and you're not in a team for this event.</Notice>;
  }

  const pendingTeam = open.data?.find((t) => t.id === pendingTeamId);

  return (
    <div className="grid lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)] gap-5 items-start">
      <Panel title="Start a team">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            run("create", () => api.post(`/team/events/${event.id}/teams`, { teamName: name }));
          }}
          className="space-y-3"
        >
          <Field label="Team name">
            <Input value={name} onChange={(e) => setName(e.target.value)} required maxLength={60} />
          </Field>
          <Button type="submit" variant="primary" busy={busy === "create"} disabled={!name.trim()}>
            Create team
          </Button>
          <p className="text-xs text-muted">
            You'll be the leader. Teams have {event.minMembers}–{event.maxMembers} members.
          </p>
        </form>
      </Panel>

      <Panel title="Or join one">
        {pendingTeamId && (
          <Notice tone="warn" className="mb-4 flex flex-wrap items-center justify-between gap-2">
            <span>
              Waiting for the leader of <strong>{pendingTeam?.name || "the team"}</strong> to accept you.
            </span>
            <Button
              className="h-7"
              busy={busy === "cancel"}
              onClick={() => run("cancel", () => api.delete(`/team/events/${event.id}/requests/mine`))}
            >
              Cancel request
            </Button>
          </Notice>
        )}
        {open.loading ? (
          <Loading />
        ) : !open.data?.length ? (
          <Empty title="No teams with free spots">Start your own team instead.</Empty>
        ) : (
          <ul className="divide-y divide-line -my-2">
            {open.data.map((t) => (
              <li key={t.id} className="py-3 flex items-center gap-3 text-sm">
                <div className="min-w-0">
                  <div className="font-medium">{t.name}</div>
                  <div className="text-xs text-muted truncate">
                    {t.members.map((m) => m.name).join(", ")} · {t.spotsLeft} spot{t.spotsLeft === 1 ? "" : "s"} left
                  </div>
                </div>
                <Button
                  className="ml-auto h-8"
                  disabled={Boolean(pendingTeamId)}
                  busy={busy === t.id}
                  onClick={() => run(t.id, () => api.post(`/team/events/${event.id}/teams/${t.id}/requests`))}
                >
                  {pendingTeamId === t.id ? "Requested" : "Ask to join"}
                </Button>
              </li>
            ))}
          </ul>
        )}
      </Panel>
      <Notice tone="error" className="lg:col-span-2">
        {error}
      </Notice>
    </div>
  );
}

export default function TeamPanel({ event, mine, reload }) {
  if (mine.team) return <MyTeam event={event} team={mine.team} reload={reload} />;
  return <FindTeam event={event} pendingTeamId={mine.pendingRequestTeamId} reload={reload} />;
}
