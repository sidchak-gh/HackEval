import { useState } from "react";
import { useNavigate } from "react-router-dom";
import api, { errorText } from "@/utils/api";
import { Button, Field, Input, Notice, Panel, Textarea } from "@/ui/kit";
import { PageTitle } from "@/ui/Layout";

const ROUNDS = [
  { id: "ppt", label: "Pitch deck", hint: "Teams upload a .pptx (max 10 slides) and it's scored slide by slide." },
  { id: "repo", label: "Code repository", hint: "Teams submit a public repo; code is analysed and reviewed." },
  { id: "viva", label: "AI viva", hint: "A member answers 5 spoken questions written from their repository's README." },
];

const EMPTY = {
  name: "",
  summary: "",
  description: "",
  date: "",
  registrationDeadline: "",
  prize: "",
  maxTeams: 20,
  minMembers: 1,
  maxMembers: 4,
};

function AiDraft({ onDraft }) {
  const [notes, setNotes] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const draft = async () => {
    setBusy(true);
    setError("");
    try {
      const res = await api.post("/ai-models/create-event-ai", { event_details: notes });
      onDraft(res.data.event);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Panel title="Draft with AI (optional)">
      <Textarea
        rows={3}
        value={notes}
        onChange={(e) => setNotes(e.target.value)}
        placeholder="e.g. 48-hour AI hackathon for college students in March, 50k prize, teams of 2–4, max 30 teams"
      />
      <div className="flex items-center gap-3 mt-3">
        <Button onClick={draft} busy={busy} disabled={!notes.trim()}>
          Fill in the form
        </Button>
        <span className="text-xs text-muted">You can edit everything before saving.</span>
      </div>
      <Notice tone="error" className="mt-3">
        {error}
      </Notice>
    </Panel>
  );
}

export default function NewEvent() {
  const navigate = useNavigate();
  const [form, setForm] = useState(EMPTY);
  const [rounds, setRounds] = useState({ ppt: "", repo: "", viva: "" });
  const [chosen, setChosen] = useState(["ppt", "repo"]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });
  const toggle = (id) => setChosen((c) => (c.includes(id) ? c.filter((x) => x !== id) : [...c, id]));

  const applyDraft = (d) => {
    const pick = (k, fallback) => (d?.[k] !== undefined && d[k] !== null && d[k] !== "" ? d[k] : fallback);
    setForm({
      name: pick("name", form.name),
      summary: pick("summary", form.summary),
      description: pick("description", form.description),
      date: String(pick("date", form.date)).slice(0, 10),
      registrationDeadline: String(pick("registrationDeadline", form.registrationDeadline)).slice(0, 10),
      prize: String(pick("prize", form.prize)),
      maxTeams: Number(pick("maxTeams", form.maxTeams)) || form.maxTeams,
      minMembers: Number(pick("minMembers", form.minMembers)) || form.minMembers,
      maxMembers: Number(pick("maxMembers", form.maxMembers)) || form.maxMembers,
    });
  };

  const submit = async (e) => {
    e.preventDefault();
    setError("");
    if (!chosen.length) return setError("Pick at least one round.");
    setBusy(true);
    try {
      const body = {
        ...form,
        maxTeams: Number(form.maxTeams),
        minMembers: Number(form.minMembers),
        maxMembers: Number(form.maxMembers),
        rounds: ROUNDS.filter((r) => chosen.includes(r.id)).map((r) => ({ id: r.id, description: rounds[r.id] })),
      };
      const res = await api.post("/org/events", body);
      navigate(`/organizer/events/${res.data.id}`, { replace: true });
    } catch (err) {
      setError(errorText(err));
      setBusy(false);
    }
  };

  return (
    <>
      <PageTitle title="New event">Participants can see the event as soon as you save it.</PageTitle>
      <div className="max-w-3xl space-y-5">
        <AiDraft onDraft={applyDraft} />

        <form onSubmit={submit} className="space-y-5">
          <Panel title="Details">
            <div className="space-y-4">
              <Field label="Event name">
                <Input value={form.name} onChange={set("name")} required maxLength={120} />
              </Field>
              <Field label="One-line summary" hint="Shown in the event list">
                <Input value={form.summary} onChange={set("summary")} maxLength={200} />
              </Field>
              <Field label="Description" hint="Theme, rules, who can take part">
                <Textarea rows={6} value={form.description} onChange={set("description")} />
              </Field>
              <div className="grid sm:grid-cols-3 gap-4">
                <Field label="Registration closes">
                  <Input type="date" value={form.registrationDeadline} onChange={set("registrationDeadline")} required />
                </Field>
                <Field label="Event date">
                  <Input type="date" value={form.date} onChange={set("date")} required />
                </Field>
                <Field label="Prize">
                  <Input value={form.prize} onChange={set("prize")} placeholder="e.g. 50,000 INR" />
                </Field>
              </div>
              <div className="grid grid-cols-3 gap-4">
                <Field label="Max teams">
                  <Input type="number" min={1} value={form.maxTeams} onChange={set("maxTeams")} required />
                </Field>
                <Field label="Min team size">
                  <Input type="number" min={1} value={form.minMembers} onChange={set("minMembers")} required />
                </Field>
                <Field label="Max team size">
                  <Input type="number" min={1} value={form.maxMembers} onChange={set("maxMembers")} required />
                </Field>
              </div>
            </div>
          </Panel>

          <Panel title="Rounds">
            <div className="space-y-3">
              {ROUNDS.map((r) => {
                const on = chosen.includes(r.id);
                return (
                  <div key={r.id} className={`rounded-md border ${on ? "border-accent" : "border-line"}`}>
                    <label className="flex items-start gap-3 px-4 py-3 cursor-pointer">
                      <input type="checkbox" checked={on} onChange={() => toggle(r.id)} className="mt-1 accent-[var(--color-accent)]" />
                      <span>
                        <span className="block text-sm font-medium">{r.label}</span>
                        <span className="block text-xs text-muted mt-0.5">{r.hint}</span>
                      </span>
                    </label>
                    {on && (
                      <div className="px-4 pb-3 pl-10">
                        <Input
                          value={rounds[r.id]}
                          onChange={(e) => setRounds({ ...rounds, [r.id]: e.target.value })}
                          placeholder="Instructions for teams (optional)"
                        />
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          </Panel>

          <Notice tone="error">{error}</Notice>
          <div className="flex gap-2">
            <Button type="submit" variant="primary" busy={busy}>
              Create event
            </Button>
            <Button onClick={() => navigate("/organizer")}>Cancel</Button>
          </div>
        </form>
      </div>
    </>
  );
}
