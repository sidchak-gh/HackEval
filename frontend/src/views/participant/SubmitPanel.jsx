import { useState } from "react";
import { useNavigate } from "react-router-dom";
import api, { errorText } from "@/utils/api";
import { Button, Field, Input, Notice, Panel, Spinner } from "@/ui/kit";
import SubmissionDetail from "@/views/shared/SubmissionDetail";

const HELP = {
  ppt: "Upload your deck as a PowerPoint file (.pptx), no more than 10 slides. Every slide is scored; results appear here in a few minutes.",
  repo: "Paste the link to a public Git repository. It's cloned, analysed and reviewed; results appear here in a few minutes.",
  viva: "One team member answers 5 spoken questions about the project. The questions are written from your repository's README, so make sure it explains what you built and how. You'll need a microphone.",
};

function FileForm({ accept, label, button, busyText, onSubmit }) {
  const [file, setFile] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  return (
    <form
      className="space-y-3"
      onSubmit={async (e) => {
        e.preventDefault();
        setBusy(true);
        setError("");
        try {
          await onSubmit(file);
        } catch (err) {
          setError(errorText(err));
          setBusy(false);
        }
      }}
    >
      <Field label={label}>
        <input
          type="file"
          accept={accept}
          disabled={busy}
          onChange={(e) => setFile(e.target.files?.[0] || null)}
          className="block w-full text-sm file:mr-3 file:rounded-md file:border file:border-line file:bg-paper file:px-3 file:h-9 file:text-sm file:cursor-pointer"
        />
      </Field>
      {busy ? (
        <p className="flex items-center gap-2 text-sm text-muted">
          <Spinner /> {busyText}
        </p>
      ) : (
        <Button type="submit" variant="primary" disabled={!file}>
          {button}
        </Button>
      )}
      <Notice tone="error">{error}</Notice>
    </form>
  );
}

function RepoForm({ onSubmit }) {
  const [url, setUrl] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  return (
    <form
      className="space-y-3"
      onSubmit={async (e) => {
        e.preventDefault();
        setBusy(true);
        setError("");
        try {
          await onSubmit(url);
        } catch (err) {
          setError(errorText(err));
          setBusy(false);
        }
      }}
    >
      <Field label="Repository URL">
        <Input
          type="url"
          placeholder="https://github.com/your-team/project"
          value={url}
          disabled={busy}
          onChange={(e) => setUrl(e.target.value)}
          required
        />
      </Field>
      {busy ? (
        <p className="flex items-center gap-2 text-sm text-muted">
          <Spinner /> Sending…
        </p>
      ) : (
        <Button type="submit" variant="primary" disabled={!url.trim()}>
          Submit repository
        </Button>
      )}
      <Notice tone="error">{error}</Notice>
    </form>
  );
}

function VivaForm({ repo, onStart }) {
  const [url, setUrl] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  return (
    <form
      className="space-y-3"
      onSubmit={async (e) => {
        e.preventDefault();
        setBusy(true);
        setError("");
        try {
          await onStart(repo ? null : url.trim());
        } catch (err) {
          setError(errorText(err));
          setBusy(false);
        }
      }}
    >
      {repo ? (
        <p className="text-sm">
          Questions will come from the README of{" "}
          <a href={repo} target="_blank" rel="noreferrer" className="text-accent hover:underline break-all">
            {repo.replace(/^https?:\/\//, "")}
          </a>
          .
        </p>
      ) : (
        <Field label="Project repository (GitHub)">
          <Input
            type="url"
            placeholder="https://github.com/your-team/project"
            value={url}
            disabled={busy}
            onChange={(e) => setUrl(e.target.value)}
            required
          />
        </Field>
      )}
      {busy ? (
        <p className="flex items-center gap-2 text-sm text-muted">
          <Spinner /> Reading your README and preparing questions…
        </p>
      ) : (
        <Button type="submit" variant="primary" disabled={!repo && !url.trim()}>
          Start viva
        </Button>
      )}
      <Notice tone="error">{error}</Notice>
    </form>
  );
}

function RoundForm({ event, round, subs, onSubmitted }) {
  const navigate = useNavigate();

  if (round.id === "ppt") {
    return (
      <FileForm
        accept=".pptx,application/vnd.openxmlformats-officedocument.presentationml.presentation"
        label="Deck (.pptx, max 10 slides)"
        button="Submit deck"
        busyText="Uploading the deck…"
        onSubmit={async (file) => {
          const fd = new FormData();
          fd.append("file", file);
          await api.post(`/team/events/${event.id}/submit/ppt`, fd);
          await onSubmitted();
        }}
      />
    );
  }
  if (round.id === "repo") {
    return (
      <RepoForm
        onSubmit={async (repo) => {
          await api.post(`/team/events/${event.id}/submit/repo`, { repo });
          await onSubmitted();
        }}
      />
    );
  }
  return (
    <VivaForm
      repo={subs?.repo?.status !== "error" ? subs?.repo?.repo : null}
      onStart={async (repo) => {
        const res = await api.post("/interview/start", { eventId: event.id, repo });
        navigate(`/events/${event.id}/viva/${res.data.sessionId}`);
      }}
    />
  );
}

export default function SubmitPanel({ event, mine, subs, reload }) {
  if (!mine.team) {
    return <Notice tone="warn">Join or create a team on the Team tab before submitting.</Notice>;
  }
  return (
    <div className="space-y-5">
      {event.rounds.map((round, i) => {
        const sub = subs?.[round.id];
        const failed = sub?.status === "error";
        return (
          <Panel
            key={round.id}
            title={
              <span>
                <span className="font-mono text-faint mr-2">0{i + 1}</span>
                {round.label}
              </span>
            }
            actions={
              sub?.status === "completed" ? (
                <span className="text-xs text-accent">Evaluated</span>
              ) : sub?.status === "processing" ? (
                <span className="text-xs text-warn">Evaluating</span>
              ) : null
            }
          >
            {round.description && <p className="text-sm mb-4 whitespace-pre-line">{round.description}</p>}
            {sub && !failed ? (
              <SubmissionDetail sub={sub} />
            ) : (
              <>
                {failed && (
                  <Notice tone="error" className="mb-4">
                    The last submission couldn't be evaluated: {sub.error || "unknown error"} Fix it and submit again.
                  </Notice>
                )}
                <p className="text-sm text-muted mb-4">{HELP[round.id]}</p>
                <RoundForm event={event} round={round} subs={subs} onSubmitted={reload} />
              </>
            )}
          </Panel>
        );
      })}
      <p className="text-xs text-muted">One submission per round per team. Any team member can submit.</p>
    </div>
  );
}
