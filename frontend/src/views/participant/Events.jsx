import { Link } from "react-router-dom";
import useData from "@/lib/useData";
import { eventPhase, formatDay } from "@/lib/format";
import { Empty, Loading, Notice, Tag } from "@/ui/kit";
import { PageTitle } from "@/ui/Layout";

export function EventRow({ event, to, right }) {
  return (
    <Link
      to={to}
      className="grid sm:grid-cols-[1fr_auto] gap-x-6 gap-y-2 px-5 py-4 hover:bg-paper/70 border-b border-line last:border-0"
    >
      <div className="min-w-0">
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-medium">{event.name}</span>
          {right}
        </div>
        {event.summary && <p className="text-sm text-muted mt-1 line-clamp-1">{event.summary}</p>}
        <div className="flex flex-wrap gap-1.5 mt-2">
          {event.rounds.map((r) => (
            <Tag key={r.id}>{r.label}</Tag>
          ))}
        </div>
      </div>
      <div className="text-sm sm:text-right text-muted space-y-0.5">
        <div>{formatDay(event.date)}</div>
        <div className="text-xs">
          {event.teamCount ?? 0}/{event.maxTeams} teams · {eventPhase(event)}
        </div>
      </div>
    </Link>
  );
}

export default function ParticipantEvents() {
  const { data, error, loading } = useData("/dev/events");

  if (loading) return <Loading />;
  if (error) return <Notice tone="error">{error}</Notice>;

  const mine = data.filter((e) => e.registered);
  const others = data.filter((e) => !e.registered);

  return (
    <>
      <PageTitle title="Events">Join a team in any event that's still open, then submit each round from the event page.</PageTitle>

      {data.length === 0 && <Empty title="No events yet">Events appear here once an organizer creates one.</Empty>}

      {mine.length > 0 && (
        <section className="mb-8">
          <h2 className="text-xs font-medium text-muted mb-2">You're registered</h2>
          <div className="bg-card border border-line rounded-lg">
            {mine.map((e) => (
              <EventRow key={e.id} event={e} to={`/events/${e.id}`} right={<Tag tone="accent">Registered</Tag>} />
            ))}
          </div>
        </section>
      )}

      {others.length > 0 && (
        <section>
          <h2 className="text-xs font-medium text-muted mb-2">{mine.length ? "Other events" : "All events"}</h2>
          <div className="bg-card border border-line rounded-lg">
            {others.map((e) => (
              <EventRow key={e.id} event={e} to={`/events/${e.id}`} />
            ))}
          </div>
        </section>
      )}
    </>
  );
}
