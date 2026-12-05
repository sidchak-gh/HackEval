import { useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import api, { errorText } from "@/utils/api";
import useData from "@/lib/useData";
import { Button, Loading, Markdown, Notice, Panel, Score, Spinner } from "@/ui/kit";
import { PageTitle } from "@/ui/Layout";
import ScoringSplit from "@/views/shared/ScoringSplit";

// Open the default microphone; if Windows can't start it (often a paired
// Bluetooth headset that isn't connected), try each other microphone in turn.
async function openMicrophone() {
  try {
    return await navigator.mediaDevices.getUserMedia({ audio: true });
  } catch (err) {
    if (!["NotReadableError", "AbortError", "NotFoundError", "OverconstrainedError"].includes(err?.name)) throw err;
    const devices = await navigator.mediaDevices.enumerateDevices();
    const inputs = devices.filter(
      (d) => d.kind === "audioinput" && d.deviceId && !["default", "communications"].includes(d.deviceId),
    );
    for (const device of inputs) {
      try {
        return await navigator.mediaDevices.getUserMedia({ audio: { deviceId: { exact: device.deviceId } } });
      } catch {
        // try the next one
      }
    }
    throw err;
  }
}

function useRecorder() {
  const [micName, setMicName] = useState("");
  const [recording, setRecording] = useState(false);
  const [seconds, setSeconds] = useState(0);
  const recorder = useRef(null);
  const chunks = useRef([]);
  const timer = useRef(null);

  const stopTracks = () => recorder.current?.stream.getTracks().forEach((t) => t.stop());
  useEffect(() => () => {
    clearInterval(timer.current);
    stopTracks();
  }, []);

  const start = async () => {
    const stream = await openMicrophone();
    setMicName(stream.getAudioTracks()[0]?.label || "");
    const mime = MediaRecorder.isTypeSupported("audio/webm") ? "audio/webm" : "";
    const rec = new MediaRecorder(stream, mime ? { mimeType: mime } : undefined);
    chunks.current = [];
    rec.ondataavailable = (e) => e.data.size && chunks.current.push(e.data);
    rec.start();
    recorder.current = rec;
    setSeconds(0);
    timer.current = setInterval(() => setSeconds((s) => s + 1), 1000);
    setRecording(true);
  };

  const stop = () =>
    new Promise((resolve) => {
      const rec = recorder.current;
      clearInterval(timer.current);
      rec.onstop = () => {
        stopTracks();
        setRecording(false);
        resolve(new Blob(chunks.current, { type: rec.mimeType || "audio/webm" }));
      };
      rec.stop();
    });

  return { recording, seconds, start, stop, micName };
}

// Turn a getUserMedia failure into something the participant can act on.
function micErrorText(err) {
  if (!window.isSecureContext || !navigator.mediaDevices?.getUserMedia) {
    return `The browser only allows the microphone on https:// or on localhost, and this page is on ${window.location.origin}. Open it as http://localhost:5173 on this computer, or serve it over https.`;
  }
  switch (err?.name) {
    case "NotAllowedError":
    case "SecurityError":
      return "Microphone permission is turned off for this site. Click the icon left of the address bar, set Microphone to Allow, then reload the page. If it's already allowed, check Windows Settings → Privacy & security → Microphone and turn on access for your browser.";
    case "NotFoundError":
    case "OverconstrainedError":
      return "No microphone was found. Plug one in (or turn it on), then try again.";
    case "NotReadableError":
    case "AbortError":
      return "Windows couldn't start any microphone. Usually this is a Bluetooth headset that's paired but not connected, or an app holding the mic (Zoom, Teams, Discord). Disconnect or connect the headset properly, or pick your laptop's microphone in Windows Settings → System → Sound → Input, then try again.";
    default:
      return `Couldn't start the microphone: ${err?.message || err?.name || "unknown error"}.`;
  }
}

const clock = (s) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;

export default function Viva() {
  const { eventId, sessionId } = useParams();
  const session = useData(`/interview/session/${sessionId}`);
  const rec = useRecorder();
  const [progress, setProgress] = useState(null); // question state after the latest answer
  const [final, setFinal] = useState(null);
  const [busy, setBusy] = useState(""); // "saving" | "scoring" | ""
  const [error, setError] = useState("");

  const state = progress ?? session.data;
  const result = final ?? state?.final;

  if (session.loading || !state) return session.error ? <Notice tone="error">{session.error}</Notice> : <Loading />;

  const back = (
    <Link to={`/events/${eventId}`} className="hover:text-ink">
      ← Back to event
    </Link>
  );

  const score = async () => {
    setError("");
    setBusy("scoring");
    try {
      const { data } = await api.post(`/interview/session/${sessionId}/finish`);
      setFinal(data.final);
      setProgress({ ...state, answeredAll: true, done: true });
    } catch (err) {
      setError(errorText(err, "Couldn't score the viva. Try again in a minute."));
    } finally {
      setBusy("");
    }
  };

  const toggle = async () => {
    setError("");
    if (!rec.recording) {
      try {
        await rec.start();
      } catch (err) {
        setError(micErrorText(err));
      }
      return;
    }
    const blob = await rec.stop();
    if (blob.size < 2000) return setError("That recording was empty. Try again and speak for a few seconds.");
    const isLast = state.questionIndex + 1 >= state.totalQuestions;
    setBusy(isLast ? "scoring" : "saving");
    try {
      const fd = new FormData();
      fd.append("sessionId", sessionId);
      fd.append("questionIndex", String(state.questionIndex));
      fd.append("file", blob, "answer.webm");
      const { data } = await api.post("/interview/answer-audio", fd);
      setProgress({
        ...state,
        question: data.nextQuestion,
        questionIndex: data.nextIndex,
        answeredAll: data.answeredAll,
        done: data.done,
      });
      if (data.final) setFinal(data.final);
    } catch (err) {
      // On the last answer a 429/5xx means it was saved but scoring failed: offer a retry.
      if (isLast && err.response?.status >= 429) setProgress({ ...state, answeredAll: true, done: false });
      setError(errorText(err, "Couldn't save that answer. Try recording it again."));
    } finally {
      setBusy("");
    }
  };

  if (state.done) {
    return (
      <>
        <PageTitle eyebrow={back} title="Viva complete" />
        <div className="space-y-5 max-w-3xl">
          {result ? (
            <>
              <Panel>
                <Score value={result.score} large />
                <div className="mt-5">
                  <Markdown>{result.summary}</Markdown>
                </div>
              </Panel>
              {result.scoring && (
                <Panel>
                  <ScoringSplit scoring={result.scoring} />
                </Panel>
              )}
              {result.answers?.length > 0 && (
                <Panel title="Your answers">
                  <ol className="space-y-5">
                    {result.answers.map((a, i) => (
                      <li key={i}>
                        <p className="text-xs text-muted">
                          Q{i + 1}. {a.question}
                        </p>
                        <p className="text-sm mt-1">{a.answer ? `"${a.answer}"` : <span className="text-faint">(nothing was heard)</span>}</p>
                        <p className="text-sm mt-1">
                          <span className="font-mono">{a.score}/10</span>
                          {a.feedback && <span className="text-muted"> · {a.feedback}</span>}
                        </p>
                      </li>
                    ))}
                  </ol>
                </Panel>
              )}
            </>
          ) : (
            <Notice tone="success">Your viva was scored. See the result on the event's Submissions tab.</Notice>
          )}
          <Link to={`/events/${eventId}`} className="text-sm text-accent hover:underline">
            Go to the event's Submissions tab
          </Link>
        </div>
      </>
    );
  }

  if (state.answeredAll) {
    return (
      <>
        <PageTitle eyebrow={back} title="AI viva" />
        <div className="max-w-3xl">
          <Panel>
            <p className="text-xl leading-snug">All {state.totalQuestions} answers are recorded.</p>
            <div className="mt-6">
              {busy === "scoring" ? (
                <p className="flex items-center gap-2 text-sm text-muted">
                  <Spinner /> Transcribing and scoring all your answers. This can take a minute or two…
                </p>
              ) : (
                <Button variant="primary" onClick={score} className="h-10 px-5">
                  {error ? "Try again" : "Score my viva"}
                </Button>
              )}
            </div>
            <Notice tone="error" className="mt-4">
              {error}
            </Notice>
          </Panel>
        </div>
      </>
    );
  }

  return (
    <>
      <PageTitle eyebrow={back} title="AI viva">
        Read the question, press Record, answer out loud, then press Stop. The next question appears straight away, and all
        your answers are scored together at the end.
      </PageTitle>

      <div className="max-w-3xl space-y-5">
        <div className="flex gap-1.5" aria-label={`Question ${state.questionIndex + 1} of ${state.totalQuestions}`}>
          {Array.from({ length: state.totalQuestions }, (_, i) => (
            <span key={i} className={`h-1 flex-1 rounded-full ${i < state.questionIndex ? "bg-accent" : i === state.questionIndex ? "bg-ink" : "bg-line"}`} />
          ))}
        </div>

        <Panel>
          <p className="font-mono text-xs text-muted mb-2">
            Question {state.questionIndex + 1} of {state.totalQuestions}
          </p>
          <p className="text-xl leading-snug">{state.question}</p>
          <div className="flex items-center gap-4 mt-6">
            {busy ? (
              <p className="flex items-center gap-2 text-sm text-muted">
                <Spinner />
                {busy === "scoring"
                  ? "That was the last question. Transcribing and scoring all your answers, this can take a minute or two…"
                  : "Saving your answer…"}
              </p>
            ) : (
              <>
                <Button variant={rec.recording ? "danger" : "primary"} onClick={toggle} className="h-10 px-5">
                  {rec.recording ? "Stop and submit" : "Record answer"}
                </Button>
                {rec.recording && (
                  <span className="flex items-center gap-2 text-sm font-mono text-danger">
                    <span className="size-2 rounded-full bg-danger animate-pulse" /> {clock(rec.seconds)}
                  </span>
                )}
                {rec.recording && rec.micName && (
                  <span className="text-xs text-muted truncate">Using {rec.micName}</span>
                )}
              </>
            )}
          </div>
          <Notice tone="error" className="mt-4">
            {error}
          </Notice>
        </Panel>

        {state.questionIndex > 0 && (
          <p className="text-sm text-muted">
            {state.questionIndex} of {state.totalQuestions} answers recorded.
          </p>
        )}
      </div>
    </>
  );
}
