// Follows GET /jobs/events (SSE) for the whole app and keeps the jobs store current.
// Reconnects after a drop, resuming with Last-Event-ID so no update is lost.
import { useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";

import { useBackend } from "@/app/backend";
import { parseSse } from "@/lib/sse";

import { useJobsStore, type JobView } from "./store";

const RECONNECT_MS = 2000;

export function useJobEvents(): void {
  const { connection, fetch } = useBackend();
  const update = useJobsStore((state) => state.update);
  const queryClient = useQueryClient();

  useEffect(() => {
    const abort = new AbortController();
    let lastEventId: string | undefined;

    async function follow(): Promise<void> {
      while (!abort.signal.aborted) {
        try {
          const headers = new Headers({ Accept: "text/event-stream" });
          if (connection.token) headers.set("Authorization", `Bearer ${connection.token}`);
          if (lastEventId) headers.set("Last-Event-ID", lastEventId);
          const response = await fetch(
            new Request(`${connection.baseUrl}/jobs/events`, { headers, signal: abort.signal }),
          );
          if (response.ok && response.body) {
            for await (const message of parseSse(response.body)) {
              if (message.event !== "job") continue;
              lastEventId = message.id ?? lastEventId;
              const job = JSON.parse(message.data) as JobView;
              update(job);
              void queryClient.invalidateQueries({ queryKey: ["jobs"] });
              // Citations looked up: the graph has new edges (Task 60).
              if (job.type === "citations.refresh" && job.status === "done") {
                void queryClient.invalidateQueries({ queryKey: ["citations"] });
              }
              // A saved search ran again: its new papers and its latest results (Task 70).
              if (job.type === "search.alerts" && job.status === "done") {
                void queryClient.invalidateQueries({ queryKey: ["searches"] });
              }
              // Retractions checked: flags, notices and the inspector's strip (Task 64).
              if (job.type === "integrity.check" && job.status === "done") {
                void queryClient.invalidateQueries({ queryKey: ["integrity"] });
                void queryClient.invalidateQueries({ queryKey: ["library"] });
              }
            }
          }
        } catch {
          // Aborted (unmount), or the backend is restarting: the loop condition decides.
        }
        await new Promise((resolve) => setTimeout(resolve, RECONNECT_MS));
      }
    }

    void follow();
    return () => {
      abort.abort();
    };
  }, [connection, fetch, update, queryClient]);
}
