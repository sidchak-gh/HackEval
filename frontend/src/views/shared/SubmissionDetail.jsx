import { useState } from "react";
import api, { errorText } from "@/utils/api";
import { formatScore, formatWhen } from "@/lib/format";
import { Button, Markdown, Notice, Score, Spinner } from "@/ui/kit";
import ScoringSplit from "@/views/shared/ScoringSplit";

function Breakdown({ items }) {
  const shown = (items || []).filter((i) => i.value !== null && i.value !== undefined);
  if (!shown.length) return null;
  return (
    <dl className="grid grid-cols-[repeat(auto-fit,minmax(130px,1fr))] gap-px bg-line border border-line rounded-md overflow-hidden">
      {shown.map((i) => (
        <div key={i.label} className="bg-card px-3 py-2.5">
          <dt className="text-xs text-muted">{i.label}</dt>
          <dd className="font-mono text-sm mt-0.5">{formatScore(i.value)}</dd>
        </div>
      ))}
    </dl>
  );
}

function List({ title, items }) {
  if (!items?.length) return null;
  return (
    <div>
      <h4 className="text-xs font-medium text-muted mb-1.5">{title}</h4>
      <ul className="text-sm space-y-1 list-disc pl-4">
        {items.map((x, i) => (
          <li key={i}>{x}</li>
        ))}
      </ul>
    </div>
  );
}

function ReportButton({ id }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const download = async () => {
    setBusy(true);
    setError("");
    try {
      const res = await api.get(`/team/submissions/${id}/report`, { responseType: "blob" });
      const url = URL.createObjectURL(res.data);
      const a = document.createElement("a");
      a.href = url;
      a.download = `code-report-${id}.pdf`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setError(errorText(err, "Couldn't download the report."));
    } finally {
      setBusy(false);
    }
  };
  return (
    <span className="inline-flex items-center gap-2">
      <Button busy={busy} onClick={download}>
        Download PDF report
      </Button>
      {error && <span className="text-xs text-danger">{error}</span>}
    </span>
  );
}

/** Everything the AI said about one submission. Used by organizers and participants. */
export default function SubmissionDetail({ sub }) {
  if (sub.status === "processing") {
    return (
      <Notice tone="warn" className="flex items-center gap-2">
        <Spinner className="size-3.5" />
        <span>
          Queued for evaluation at {formatWhen(sub.submittedAt)}. Usually 1–3 minutes, longer if many teams submit at
          once. This updates by itself; you can leave the page.
        </span>
      </Notice>
    );
  }
  if (sub.status === "error") {
    return <Notice tone="error">Evaluation failed: {sub.error || "unknown error"}</Notice>;
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <Score value={sub.score} large />
          <div className="text-xs text-muted mt-1">
            {sub.manualScore !== null ? (
              <>
                Set by the organizer. Automatic score was {formatScore(sub.aiScore)}.
              </>
            ) : (
              "Automatic score"
            )}
            {sub.grade && <> · Grade {sub.grade}</>}
            {sub.language && <> · {sub.language}</>}
            {sub.risk !== null && sub.risk !== undefined && sub.scoring && <> · Risk {formatScore(sub.risk)}</>}
            {" · "}Submitted {formatWhen(sub.submittedAt)}
          </div>
        </div>
        <div className="flex flex-wrap gap-2 text-sm">
          {sub.fileUrl && (
            <a href={sub.fileUrl} target="_blank" rel="noreferrer" className="text-accent hover:underline">
              Download deck
            </a>
          )}
          {sub.repo && (
            <a href={sub.repo} target="_blank" rel="noreferrer" className="text-accent hover:underline break-all">
              {sub.repo.replace(/^https?:\/\//, "")}
            </a>
          )}
          {sub.pdfUrl && (
            <a href={sub.pdfUrl} target="_blank" rel="noreferrer" className="text-accent hover:underline">
              Project PDF
            </a>
          )}
        </div>
      </div>

      <Breakdown items={sub.breakdown} />

      <ScoringSplit scoring={sub.scoring} />

      {(sub.strengths?.length || sub.weaknesses?.length || sub.missing?.length) > 0 && (
        <div className="grid sm:grid-cols-3 gap-5">
          <List title="Strengths" items={sub.strengths} />
          <List title="Weaknesses" items={sub.weaknesses} />
          <List title="Missing sections" items={sub.missing} />
        </div>
      )}

      {sub.roundId === "viva" && sub.answers?.length > 0 && (
        <div>
          <h4 className="text-xs font-medium text-muted mb-2">
            Questions and answers{sub.takenBy && <> · answered by {sub.takenBy}</>}
          </h4>
          <ol className="border border-line rounded-md divide-y divide-line">
            {sub.answers.map((qa, i) => (
              <li key={i} className="px-4 py-3 text-sm">
                <div className="flex justify-between gap-4">
                  <p className="font-medium">
                    {i + 1}. {qa.question}
                  </p>
                  <span className="font-mono text-xs text-muted whitespace-nowrap">{qa.score ?? "-"}/10</span>
                </div>
                <p className="text-muted mt-1">{qa.answer}</p>
                {qa.feedback && <p className="text-xs mt-1.5 text-accent">{qa.feedback}</p>}
              </li>
            ))}
          </ol>
        </div>
      )}

      {sub.feedback && (
        <div>
          <h4 className="text-xs font-medium text-muted mb-2">Feedback</h4>
          <div className="border border-line rounded-md px-4 py-3 bg-paper/40">
            <Markdown>{sub.feedback}</Markdown>
          </div>
        </div>
      )}

      {sub.suggestions && (
        <details className="border border-line rounded-md px-4 py-3">
          <summary className="text-sm font-medium cursor-pointer">Suggested code changes</summary>
          <div className="mt-3">
            <Markdown>{sub.suggestions}</Markdown>
          </div>
        </details>
      )}

      {sub.hasReport && <ReportButton id={sub.id} />}
    </div>
  );
}
