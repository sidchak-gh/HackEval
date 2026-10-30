import { Link, NavLink, Outlet, useNavigate } from "react-router-dom";
import { homeFor, useAuth } from "@/lib/session";
import ErrorBoundary from "./ErrorBoundary";

export function Wordmark({ to = "/" }) {
  return (
    <Link to={to} className="flex items-center gap-2 font-semibold tracking-tight">
      <img src="/favicon.svg" alt="" className="size-6" />
      HackEval
    </Link>
  );
}

/** Frame for every logged-in page. */
export default function Layout() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const organizer = user?.role === "organizer";
  const links = organizer
    ? [{ to: "/organizer", label: "My events", end: true }, { to: "/organizer/new", label: "New event" }]
    : [{ to: "/events", label: "Events", end: true }];

  return (
    <div className="min-h-screen flex flex-col">
      <header className="border-b border-line bg-card">
        <div className="max-w-6xl mx-auto px-5 h-14 flex items-center gap-8">
          <Wordmark to={homeFor(user)} />
          <nav className="flex gap-5 text-sm">
            {links.map((l) => (
              <NavLink
                key={l.to}
                to={l.to}
                end={l.end}
                className={({ isActive }) => (isActive ? "text-ink font-medium" : "text-muted hover:text-ink")}
              >
                {l.label}
              </NavLink>
            ))}
          </nav>
          <div className="ml-auto flex items-center gap-4 text-sm">
            <span className="hidden sm:block text-muted">
              {user?.name}
              <span className="ml-2 text-xs text-faint">{organizer ? "Organizer" : "Participant"}</span>
            </span>
            <button
              type="button"
              className="text-muted hover:text-ink cursor-pointer"
              onClick={() => {
                logout();
                navigate("/login");
              }}
            >
              Log out
            </button>
          </div>
        </div>
      </header>
      <main className="flex-1 w-full max-w-6xl mx-auto px-5 py-8">
        <ErrorBoundary>
          <Outlet />
        </ErrorBoundary>
      </main>
    </div>
  );
}

export function PageTitle({ eyebrow, title, children, actions }) {
  return (
    <div className="flex flex-wrap items-end justify-between gap-4 mb-6">
      <div>
        {eyebrow && <div className="text-xs text-muted mb-1">{eyebrow}</div>}
        <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
        {children && <div className="text-sm text-muted mt-1.5 max-w-2xl">{children}</div>}
      </div>
      {actions && <div className="flex gap-2">{actions}</div>}
    </div>
  );
}
