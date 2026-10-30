import { useCallback, useEffect, useRef, useState } from "react";
import api, { errorText } from "@/utils/api";

/**
 * GET a URL and keep it fresh.
 *
 * Reloads when the tab regains focus, and every `poll` ms while
 * `shouldPoll(data)` is true. That keeps both sides of an event in sync
 * (e.g. a request accepted by the team leader in another browser) without a manual refresh.
 */
export default function useData(url, { poll = 0, shouldPoll = () => true } = {}) {
  // `loadedUrl` records which URL the current data belongs to; while it differs
  // from `url` the first load for that URL is still in flight.
  const [result, setResult] = useState({ loadedUrl: null, data: null, error: "" });
  const shouldPollRef = useRef(shouldPoll);

  useEffect(() => {
    shouldPollRef.current = shouldPoll;
  });

  const fetchNow = useCallback(async () => {
    try {
      const res = await api.get(url);
      setResult({ loadedUrl: url, data: res.data, error: "" });
    } catch (err) {
      setResult((prev) =>
        // Keep showing old data if a background refresh fails.
        prev.loadedUrl === url && prev.data !== null
          ? prev
          : { loadedUrl: url, data: null, error: errorText(err, "Couldn't load this.") },
      );
    }
  }, [url]);

  useEffect(() => {
    if (url) fetchNow();
  }, [url, fetchNow]);

  useEffect(() => {
    window.addEventListener("focus", fetchNow);
    return () => window.removeEventListener("focus", fetchNow);
  }, [fetchNow]);

  const { data } = result;
  useEffect(() => {
    if (!poll || data === null || !shouldPollRef.current(data)) return;
    const id = setInterval(fetchNow, poll);
    return () => clearInterval(id);
  }, [poll, data, fetchNow]);

  const loading = result.loadedUrl !== url;
  return {
    data: loading ? null : result.data,
    error: loading ? "" : result.error,
    loading,
    reload: fetchNow,
  };
}
