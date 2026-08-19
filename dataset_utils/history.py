from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, List, Optional
import pickle
from pathlib import Path
import pandas as pd
import matplotlib.pyplot as plt

from reasoning_rules.std_rules.std_rules import AXIOMATIC_RULES, CORE_RULES
from reasoning_rules.custom_rules.city_transportation_rules import STATIC_RULES, STREAM_RULES

RULE_LIST = [x[0] for x in [*AXIOMATIC_RULES, *CORE_RULES, *STATIC_RULES, *STREAM_RULES]]

RULE_METRICS = ("calls", "fires", "derivations", "new_triples")
_METRIC_LABELS = {
    "calls": "Calls",
    "fires": "Fires",
    "derivations": "Derivations",
    "new_triples": "New Triples",
}

DATA_COLUMNS = [
        "IN-set Size",
        "Input Facts",
        "Inferred Facts",
        "Justification Size",
]

@dataclass
class HistoryEntry:
    loop: int

    # Timing
    current_time: Optional[datetime] = None
    window_start: Optional[datetime] = None
    window_expiry: Optional[datetime] = None

    # Stream update
    added_triples: int = 0
    no_new_events: bool = False

    # JTMS statistics
    in_set_size: int = 0
    input_facts: int = 0
    inferred_facts: int = 0
    justification_size: int = 0

    # Rule frequency statistics -- a cumulative snapshot at this loop,
    rule_frequency: Dict[str, Dict[str, int]] = field(default_factory=dict)

    def rule_totals(self) -> Dict[str, int]:
        """Sum each rule-frequency metric across all rules at this loop."""
        totals = {m: 0 for m in RULE_METRICS}
        for stats in self.rule_frequency.values():
            for m in RULE_METRICS:
                totals[m] += stats.get(m, 0)
        return totals


@dataclass
class History:
    entries: List[HistoryEntry] = field(default_factory=list)

    # Rule-frequency counters live here now -- a reasoner holds a
    # reference to this same History instance and calls record_call()
    # directly from inside its forward-chain loop. add_entry() then
    # snapshots these counters automatically, so there's no separate
    # tracker object to keep in sync anymore.
    call_counts: Counter = field(default_factory=Counter)
    fire_counts: Counter = field(default_factory=Counter)
    derivation_counts: Counter = field(default_factory=Counter)
    new_triple_counts: Counter = field(default_factory=Counter)

    # ------------------------------------------------------- rule tracking
    def record_call(self, rule_name, results):
        """
        Call once per rule per forward-chain iteration, from inside a
        reasoner's rule-application loop (e.g. `self.history.record_call(...)`
        in JTMS._forward_chain / NaiveReasoner._rebuild).

        results       : the list/iterable of (consequent, antecedents)
                        pairs the rule returned on this call.
        in_set_before : the IN-set as it stood immediately before this
                        call -- used to tell a genuinely new derivation
                        apart from a re-derivation of something already
                        believed. Safe to pass the live set reference as
                        long as it isn't reassigned until after the
                        whole rule batch for this iteration is recorded.
        """
        results = list(results) if results is not None else []
        self.call_counts[rule_name] += 1
        if results:
            self.fire_counts[rule_name] += 1
            self.derivation_counts[rule_name] += len(results)
            # for _, _antecedents in results:
            #     self.derivation_counts[rule_name] += 1
            # if consequent not in in_set_before:
            #     self.new_triple_counts[rule_name] += 1

    def record_new_triple(self, before_just, new_just):
        for k, new_v in new_just.items():
            before_v = before_just.get(k, [])

            before_counts = Counter(j.rule_name for j in before_v)
            new_counts = Counter(j.rule_name for j in new_v)

            for rule_name, new_count in new_counts.items():
                extra_count = new_count - before_counts.get(rule_name, 0)

                if extra_count > 0:
                    self.new_triple_counts[rule_name] += extra_count

    # def record_new_triple(self, before_just, justifications):
        # for k, v in justifications.items():
        #     rule_counts = Counter(j.rule_name for j in v)
        #
        #     print("Key:", k)
        #     for rule_name, count in rule_counts.items():
        #         # print(f"  {rule_name}: {count}")
        #         self.new_triple_counts[rule_name] += count

    def reset_rule_counts(self):
        """
        Clear the cumulative rule counters. Call this when starting a
        fresh run against a fresh reasoner -- NOT between loops of the
        same run, or the per-loop deltas in to_rule_frequency_dataframe()
        will come out wrong (they diff consecutive cumulative snapshots).
        """
        self.call_counts.clear()
        self.fire_counts.clear()
        self.derivation_counts.clear()
        self.new_triple_counts.clear()

    def rule_frequency_summary(self) -> Dict[str, Dict[str, int]]:
        """Current cumulative per-rule counts, sorted by call count descending."""
        rule_names = (
            set(self.call_counts) | set(self.fire_counts)
            | set(self.derivation_counts) | set(self.new_triple_counts)
        )
        rows = {
            name: {
                "calls": self.call_counts.get(name, 0),
                "fires": self.fire_counts.get(name, 0),
                "derivations": self.derivation_counts.get(name, 0),
                "new_triples": self.new_triple_counts.get(name, 0),
            }
            for name in rule_names
        }
        return dict(sorted(rows.items(), key=lambda kv: kv[1]["new_triples"], reverse=True))

    def print_rule_frequency_totals(self, cols =[]):
        """Print the current cumulative totals, independent of any loop entry."""
        summary = self.rule_frequency_summary()
        if not summary:
            print("\n=== Rule frequency (cumulative totals) ===")
            print("(No rules recorded.)")
            return
        df = pd.DataFrame.from_dict(summary, orient="index").rename_axis("rule").reset_index()
        print("\n=== Rule frequency (cumulative totals) ===")
        # Ensure column order and nice alignment
        cols = ["rule", "calls", "fires", "derivations", "new_triples"]
        df = df[cols]
        print(df.to_string(index=False))

    # ------------------------------------------------------------ entries
    def add_entry(
        self,
        loop: int,
        in_set_size: int,
        input_facts: int,
        inferred_facts: int,
        justification_size: int,
        current_time: Optional[datetime] = None,
        window_start: Optional[datetime] = None,
        window_expiry: Optional[datetime] = None,
        added_triples: int = 0,
        no_new_events: bool = False,
        rule_frequency: Optional[Dict[str, Dict[str, int]]] = None,
    ):
        """
        Records one loop's snapshot. `rule_frequency` is normally left
        as None -- in that case the snapshot is taken automatically
        from this History's own counters (populated via record_call()
        calls made by the reasoner during this loop). Pass an explicit
        dict only if you need to override that for some reason.
        """
        snapshot = dict(rule_frequency) if rule_frequency is not None else self.rule_frequency_summary()
        self.entries.append(
            HistoryEntry(
                loop=loop,
                current_time=current_time,
                window_start=window_start,
                window_expiry=window_expiry,
                added_triples=added_triples,
                no_new_events=no_new_events,
                in_set_size=in_set_size,
                input_facts=input_facts,
                inferred_facts=inferred_facts,
                justification_size=justification_size,
                rule_frequency=snapshot,
            )
        )

    def to_dataframe(self) -> pd.DataFrame:
        """Return the history as a pandas DataFrame, one row per loop.
        Includes rule-frequency TOTALS (summed across all rules) as
        cumulative columns; use to_rule_frequency_dataframe() for the
        per-rule breakdown."""
        rows = []
        for h in self.entries:
            totals = h.rule_totals()
            rows.append({
                "Loop": h.loop,
                "Current Time": h.current_time,
                "Window Start": h.window_start,
                "Window Expiry": h.window_expiry,
                "Added Triples": h.added_triples,
                "No New Events": h.no_new_events,
                "IN-set Size": h.in_set_size,
                "Input Facts": h.input_facts,
                "Inferred Facts": h.inferred_facts,
                "Justification Size": h.justification_size,
                "Rule Calls (cumulative)": totals["calls"],
                "Rule Fires (cumulative)": totals["fires"],
                "Rule Derivations (cumulative)": totals["derivations"],
                "New Triples (cumulative)": totals["new_triples"],
            })
        return pd.DataFrame(rows)

    def to_rule_frequency_dataframe(self) -> pd.DataFrame:
        """
        Long-format DataFrame: one row per (loop, rule).

        For each rule at each timestamp/loop:
          - '(this loop)' stores the actual number of times the rule
            fired during that loop.
          - '(cumulative)' stores the running total across all loops.
        """

        rows = []
        cumulative: Dict[str, Dict[str, int]] = {}  # Running totals for each rule and metric

        for h in self.entries:
            current = h.rule_frequency or {}
            rule_names = set(current) | set(cumulative)  # Include rules that appeared previously as well

            for rule_name in rule_names:

                current_stats = current.get(rule_name, {})
                cumulative_stats = cumulative.setdefault(rule_name, {})
                row = {
                    "Loop": h.loop,
                    "Current Time": h.current_time,
                    "Rule": rule_name
                }

                for m in RULE_METRICS:
                    label = _METRIC_LABELS[m]
                    current_value = current_stats.get(m, 0)  # Number recorded for this particular loop/timestamp
                    cumulative_stats[m] = (cumulative_stats.get(m,
                                                                0) + current_value)  # Add this loop's value to the running cumulative total

                    row[f"{label} (this loop)"] = current_value
                    row[f"{label} (cumulative)"] = cumulative_stats[m]

                rows.append(row)

        return pd.DataFrame(rows)

    def last(self) -> Optional[HistoryEntry]:
        return self.entries[-1] if self.entries else None

    def __len__(self):
        return len(self.entries)

    def __iter__(self):
        return iter(self.entries)

    def print_summary(self):
        for h in self.entries:
            print("=" * 70)
            print(f"Loop {h.loop}")

            if h.current_time is not None:
                print(f"Current Time : {h.current_time}")
                print(f"Window Start : {h.window_start}")
                print(f"Window Expiry: {h.window_expiry}")
                print()

            if h.no_new_events:
                print("No new events.")
            else:
                print(f"Added {h.added_triples} triples.")

            print(f"Current IN-set size       : {h.in_set_size}")
            print(f"Input facts               : {h.input_facts}")
            print(f"Inferred facts            : {h.inferred_facts}")
            print(f"Current justification size: {h.justification_size}")

            if h.rule_frequency:
                totals = h.rule_totals()
                print(f"Rule fires (cumulative)   : {totals['fires']}")
                print(f"New triples (cumulative)  : {totals['new_triples']}")

    def print_rule_frequency(self, loop: Optional[int] = None, cumulative: bool = True):
        """
        Print a per-rule frequency table for one loop's snapshot.
        Defaults to the most recent entry and cumulative counts; pass
        cumulative=False to see just the delta from the previous loop
        instead (how much each rule fired during that one loop).
        """
        if not self.entries:
            print("No history entries recorded.")
            return

        if loop is None:
            entry = self.entries[-1]
            idx = len(self.entries) - 1
        else:
            idx = next((i for i, h in enumerate(self.entries) if h.loop == loop), None)
            if idx is None:
                print(f"No entry recorded for loop {loop}.")
                return
            entry = self.entries[idx]

        if cumulative:
            rows = entry.rule_frequency
            title = f"Rule frequency (cumulative) @ loop {entry.loop}"
        else:
            prev = self.entries[idx - 1].rule_frequency if idx > 0 else {}
            rule_names = set(entry.rule_frequency) | set(prev)
            rows = {
                name: {
                    m: entry.rule_frequency.get(name, {}).get(m, 0) - prev.get(name, {}).get(m, 0)
                    for m in RULE_METRICS
                }
                for name in rule_names
            }
            title = f"Rule frequency (this loop) @ loop {entry.loop}"

        print(f"\n=== {title} ===")
        header = f"{'rule':<20}{'calls':>8}{'fires':>8}{'derivations':>14}{'new_triples':>14}"
        print(header)
        print("-" * len(header))
        for name, stats in sorted(rows.items(), key=lambda kv: kv[1].get("calls", 0), reverse=True):
            print(f"{name:<20}{stats.get('calls', 0):>8}{stats.get('fires', 0):>8}"
                  f"{stats.get('derivations', 0):>14}{stats.get('new_triples', 0):>14}")

    def plot(self , columns=None, image_path: str | None = None):
        """Plot selected history metrics against current time.

            Parameters
            ----------
            columns : list[str], optional
                Names of the metric columns to plot. If None, all default
                metrics are plotted.
            """

        df = self.to_dataframe()

        # Ignore entries without timestamps (e.g., Loop 0)
        df = df[df["Current Time"].notna()].copy()

        if df.empty:
            raise ValueError("No entries with current_time available to plot.")

        df = df.sort_values("Current Time")
        if columns is None:
            columns = DATA_COLUMNS

        plt.figure(figsize=(12, 6))

        for column in columns:
            if column not in DATA_COLUMNS:
                print(f"column not found in the Stored data columns: {column}")
                continue
            plt.plot(df["Current Time"], df[column], marker=".", label=column)

        plt.xlabel("Current Time")
        plt.ylabel("Number of Facts")
        plt.title("JTMS Memory Statistics Over Time")
        plt.grid(True)
        plt.legend()
        plt.tight_layout()
        if image_path is not None:
            plt.savefig(image_path)
        plt.show()

    def plot_rule_frequency(self, metric: str = "calls", cumulative: bool = False, use_time: bool = True,
                             rules: list[str] | None = None, image_path: str | None = None,):
        """
        Plot per-rule frequency over the course of the run, one line
        per rule (top_n busiest rules only, to keep it readable).

        metric     : "calls" | "fires" | "derivations" | "new_triples"
        cumulative : False (default) plots the per-loop delta -- rule
                     activity during each individual streaming step.
                     True plots the running total instead.
        rules : list[str] | None, default=None
                    Rule names to plot individually. If None or empty, aggregate the
                    selected metric across all rules and plot one line.
        use_time   : plot against Current Time if any entries have it,
                     else fall back to Loop number.
        """
        if metric not in _METRIC_LABELS:
            raise ValueError(f"Unknown metric '{metric}'. Choose from {list(_METRIC_LABELS)}.")

        df = self.to_rule_frequency_dataframe()
        if df.empty:
            raise ValueError("No rule frequency data recorded to plot.")

        col = f"{_METRIC_LABELS[metric]} ({'cumulative' if cumulative else 'this loop'})"
        x_col = "Current Time" if (use_time and df["Current Time"].notna().any()) else "Loop"

        if rules:
            for rule in rules:

                if rule not in RULE_LIST:
                    print(f"Rule not found in the frequency data: {rule}")
                    continue

                sub = df[df["Rule"] == rule].sort_values(x_col)
                plt.plot(sub[x_col], sub[col], marker=".", label=rule)
            title = f"Rule {_METRIC_LABELS[metric]} over time"

        else:
            aggregated = (df.groupby(x_col, as_index=False)[col].sum().sort_values(x_col))

            plt.plot(aggregated[x_col],aggregated[col],marker=".",label="All rules")

            title = f"Aggregated rule {_METRIC_LABELS[metric]} over time"

        plt.xlabel(x_col)
        plt.ylabel(col)
        plt.title(f"{title} "f"({'cumulative' if cumulative else 'per loop'})")
        plt.grid(True)
        plt.legend()
        plt.tight_layout()
        if image_path is not None:
            plt.savefig(image_path)
        plt.show()

# ------------------------------------------------------ persistence

    def dump(self, path: str | Path) -> None:
        """
        Serialize this History instance to a pickle file.

        Parameters
        ----------
        path : str or Path
            File path to write the pickle to. If the file exists it will
            be overwritten.
        """
        path = Path(path)
        with path.open("wb") as f:
            pickle.dump(self, f)

    @classmethod
    def read(cls, path: str | Path) -> "History":
        """
        Load a History instance from a pickle file.

        Parameters
        ----------
        path : str or Path
            File path to read the pickle from.

        Returns
        -------
        History
            The deserialized History object.
        """
        path = Path(path)
        with path.open("rb") as f:
            return pickle.load(f)