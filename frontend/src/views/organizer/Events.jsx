import { Link } from "react-router-dom";
import useData from "@/lib/useData";
import { Empty, Loading, Notice } from "@/ui/kit";
import { PageTitle } from "@/ui/Layout";
import { EventRow } from "@/views/participant/Events";

export default function OrganizerEvents() {
  const { data, error, loading } = useData("/org/events");

  const newButton = (
    <Link to="/organizer/new" className="rounded-md bg-accent text-white px-3.5 h-9 inline-flex items-center text-sm font-medium hover:bg-accent-hover">
      New event
    </Link>
  );

  if (loading) return <Loading />;
  if (error) return <Notice tone="error">{error}</Notice>;

  return (
    <>
      <PageTitle title="My events" actions={newButton}>
        Events you created. Open one to see its teams, read AI feedback and adjust scores.
      </PageTitle>
      {data.length === 0 ? (
        <Empty title="You haven't created an event yet">
          <Link to="/organizer/new" className="text-accent hover:underline">
            Create your first event
          </Link>
        </Empty>
      ) : (
        <div className="bg-card border border-line rounded-lg">
          {data.map((e) => (
            <EventRow
              key={e.id}
              event={e}
              to={`/organizer/events/${e.id}`}
              right={<span className="text-xs text-muted">{e.submissionCount} submissions</span>}
            />
          ))}
        </div>
      )}
    </>
  );
}
