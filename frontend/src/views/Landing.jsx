import { Link, Navigate } from "react-router-dom";
import { homeFor, useAuth } from "@/lib/session";
import { Wordmark } from "@/ui/Layout";

const ROUNDS = [
  {
    name: "Pitch deck",
    what: "Teams upload a .pptx of up to 10 slides. Every slide is read and scored for clarity, design and story, then the deck is checked for missing sections.",
  },
  {
    name: "Code repository",
    what: "Teams submit a public repo link. The code is cloned, linted, checked for duplication and reviewed for logic and style. A PDF report is included.",
  },
  {
    name: "AI viva",
    what: "A team member answers five spoken questions written from the project's GitHub README. Answers are transcribed and marked one by one.",
  },
];

export default function Landing() {
  const { user, ready } = useAuth();
  if (ready && user) return <Navigate to={homeFor(user)} replace />;

  return (
    <div className="min-h-screen flex flex-col">
      <header className="max-w-5xl w-full mx-auto px-5 h-16 flex items-center justify-between">
        <Wordmark />
        <nav className="flex items-center gap-5 text-sm">
          <Link to="/login" className="text-muted hover:text-ink">
            Log in
          </Link>
          <Link to="/signup" className="rounded-md bg-ink text-paper px-3.5 h-9 inline-flex items-center hover:bg-ink/85">
            Create account
          </Link>
        </nav>
      </header>

      <main className="flex-1 max-w-5xl w-full mx-auto px-5">
        <section className="pt-16 pb-14 border-b border-line">
          <p className="font-mono text-xs text-accent mb-4">AI Powered Hackathon Evaluation Platform</p>
          <h1 className="text-4xl sm:text-5xl font-semibold tracking-tight leading-[1.1] max-w-3xl">
            Judge every submission the same way, in minutes instead of days.
          </h1>
          <p className="text-muted mt-5 max-w-xl leading-relaxed">
            Organizers set up an event and pick its rounds. Teams register and submit. HackEval scores each submission,
            writes feedback, and keeps a live leaderboard. Organizers can adjust any score.
          </p>
          <div className="flex gap-3 mt-8">
            <Link to="/signup" className="rounded-md bg-accent text-white px-4 h-10 inline-flex items-center text-sm font-medium hover:bg-accent-hover">
              Get started
            </Link>
            <Link to="/login" className="rounded-md border border-line bg-card px-4 h-10 inline-flex items-center text-sm hover:border-ink/40">
              I have an account
            </Link>
          </div>
        </section>

        <section className="py-12 grid md:grid-cols-[180px_1fr] gap-8">
          <h2 className="text-sm font-semibold">Three kinds of round</h2>
          <ol className="divide-y divide-line border-y border-line">
            {ROUNDS.map((r, i) => (
              <li key={r.name} className="py-5 grid sm:grid-cols-[40px_160px_1fr] gap-x-4 gap-y-1">
                <span className="font-mono text-sm text-faint">0{i + 1}</span>
                <span className="font-medium">{r.name}</span>
                <span className="text-sm text-muted leading-relaxed">{r.what}</span>
              </li>
            ))}
          </ol>
        </section>

        <section className="pb-16 grid md:grid-cols-[180px_1fr] gap-8">
          <h2 className="text-sm font-semibold">Who does what</h2>
          <div className="grid sm:grid-cols-2 gap-8 text-sm leading-relaxed">
            <div>
              <h3 className="font-medium mb-2">Organizers</h3>
              <ul className="text-muted space-y-1.5">
                <li>Create an event, or let AI draft it from a few notes</li>
                <li>See every team and every submission</li>
                <li>Read the AI feedback and override scores</li>
              </ul>
            </div>
            <div>
              <h3 className="font-medium mb-2">Participants</h3>
              <ul className="text-muted space-y-1.5">
                <li>Create a team or ask to join one</li>
                <li>Submit each round and get detailed feedback</li>
                <li>Follow the leaderboard</li>
              </ul>
            </div>
          </div>
        </section>
      </main>

      <footer className="border-t border-line">
        <div className="max-w-5xl mx-auto px-5 h-14 flex items-center text-xs text-faint">HackEval</div>
      </footer>
    </div>
  );
}
