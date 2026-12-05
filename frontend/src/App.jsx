import { Navigate, Route, Routes } from "react-router-dom";
import { RequireRole } from "@/lib/auth";
import Layout from "@/ui/Layout";
import Landing from "@/views/Landing";
import { Login, Signup } from "@/views/Auth";
import ParticipantEvents from "@/views/participant/Events";
import ParticipantEvent from "@/views/participant/Event";
import Viva from "@/views/participant/Viva";
import OrganizerEvents from "@/views/organizer/Events";
import NewEvent from "@/views/organizer/NewEvent";
import OrganizerEvent from "@/views/organizer/Event";

export default function App() {
  return (
    <Routes>
      <Route path="/" element={<Landing />} />
      <Route path="/login" element={<Login />} />
      <Route path="/signup" element={<Signup />} />

      <Route
        element={
          <RequireRole role="participant">
            <Layout />
          </RequireRole>
        }
      >
        <Route path="/events" element={<ParticipantEvents />} />
        <Route path="/events/:id" element={<ParticipantEvent />} />
        <Route path="/events/:eventId/viva/:sessionId" element={<Viva />} />
      </Route>

      <Route
        element={
          <RequireRole role="organizer">
            <Layout />
          </RequireRole>
        }
      >
        <Route path="/organizer" element={<OrganizerEvents />} />
        <Route path="/organizer/new" element={<NewEvent />} />
        <Route path="/organizer/events/:id" element={<OrganizerEvent />} />
      </Route>

      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
