"""Task 3.3: append-only CSV event log. The column list is FROZEN: analysis (7.1) depends on it."""
import csv, os

FIELDS = ["run_id", "scenario", "method", "budget_frac", "seed", "cycle", "event",
          "qid", "qtype", "partitions", "seconds", "predicted_seconds",
          "files_read", "bytes_read", "n_files_before", "n_files_after", "bytes", "rows",
          "budget_available", "debt", "decision", "reason", "benefit_s"]

EVENTS = ("ingest", "query", "decision", "compact", "cycle_end", "run_complete")
REASONS = ("fits_budget", "over_budget", "not_worth_it", "actual_budget_exhausted", "unbudgeted")


class EventLog:
    def __init__(self, path, meta):
        self.meta = meta
        new = not os.path.exists(path)
        self.f = open(path, "a", newline="")
        self.w = csv.DictWriter(self.f, fieldnames=FIELDS)
        if new:
            self.w.writeheader()

    def write(self, **row):
        unknown = set(row) - set(FIELDS)
        if unknown:
            raise KeyError(f"not in the frozen schema: {sorted(unknown)}")
        self.w.writerow({**self.meta, **row})
        self.f.flush()   # a crash keeps everything logged so far

    def close(self):
        self.f.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
