
import pandas as pd
from datetime import datetime, timedelta, timezone
from collections import defaultdict, Counter
from rdflib import Graph, Literal, Namespace, RDF, URIRef, XSD
from pathlib import Path
from typing import Iterable

from reasoning_model.JTMS import JTMS
from reasoning_rules.custom_rules.city_transportation_rules import STREAM_RULES, STATIC_RULES
from dataset_utils.core import StreamEvent

EX = Namespace("http://example.org/transit#")
# Resolve input files relative to the project root, not the caller's directory.
ROOT = Path(__file__).resolve().parent.parent
DEFAULT_STATIC = ROOT / "city_transit_dataset_ABox.ttl"
DEFAULT_STREAM = ROOT / "city_transit_dataset_TBox.ttl"
DEFAULT_QUERY = ROOT / "sparql.rq"

class TransitStreamReasoner:
    def __init__(self, window: timedelta, include_core: bool = True, include_axiomatic: bool = True,
                 static_path = DEFAULT_STATIC, stream_path = DEFAULT_STREAM,
                 verbose: bool = False, history=None, max_workers: int | None = None):

        if window <= timedelta(0):
            raise ValueError("window must be positive")
        self.window = window

        try:
            self.static_graph = Graph().parse(static_path, format='turtle')
            self.stream_graph = Graph().parse(stream_path, format='turtle')
        except FileNotFoundError as exc:
            raise FileNotFoundError(f"Could not find RDF/Turtle file: {exc.filename}") from exc

        self.jtms = JTMS(
            streaming_rules = STREAM_RULES,  static_rules = STATIC_RULES,
            include_core = include_core, include_axiomatic = include_axiomatic,
            verbose = verbose, history = history, max_workers = max_workers
        )

    def load_static(self, triples: Iterable[tuple]) -> None:
        """Load schema, vehicles, lines, and plans once; never expire them."""
        self.jtms.load_premises(triples, is_static=True)

    def _as_datetime(self, value: Literal) -> datetime:
        parsed = value.toPython()
        if not isinstance(parsed, datetime):
            # Fall back to ISO-8601 parsing when rdflib does not infer xsd:dateTime.
            parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        # Make timezone-naive and timezone-aware values comparable in one stream.
        if parsed.tzinfo is not None:
            return parsed.astimezone(timezone.utc).replace(tzinfo=None)
        return parsed

    def read_stream_events(self, stream_graph: Graph) -> list[StreamEvent]:
        """Extract observation-centred event bundles and sort them by event time."""
        events = []
        for identifier, timestamp in stream_graph.subject_objects(EX.atTime):
            if not isinstance(timestamp, Literal):
                raise ValueError(f"{identifier} has a non-literal ex:atTime value")
            # Keep every predicate for this observation together so it can expire atomically.
            triples = frozenset(stream_graph.triples((identifier, None, None)))
            if not triples:
                continue
            events.append(StreamEvent(identifier, self._as_datetime(timestamp), triples))
        return sorted(events, key=lambda event: (event.event_time, str(event.identifier)))

    def build_stream_events_by_time(self):
        events = self.read_stream_events(self.stream_graph)

        events_by_time = defaultdict(list)
        for event in events:
            events_by_time[event.event_time].append(event)

        # print(f'Static triples: {len(static_graph):,}')
        # print(f'Stream triples: {len(stream_graph):,}')
        # print(f'Observations: {len(events):,}')
        # print(f'Timestamps: {len(events_by_time):,}')
        # for event_time, tick_events in sorted(events_by_time.items()):
        #     print(event_time.isoformat(sep=' '), f'  {len(tick_events):3d} observations')

        return dict(sorted(events_by_time.items()))


    def run(self, history):

        print(f"{'=' * 25}Loading Static Background triples{'=' * 25}")
        self.load_static(self.static_graph)
        print("static justifications     ->", len(self.jtms.justifications))
        print("static inferred facts     ->", len(self.jtms.inferred_facts))
        print("total static input facts  ->", len(self.jtms.input_lookup))
        print("total static triples      ->", len(self.jtms.in_set))
        # reasoner.jtms.justifications.items()
        self.jtms.history.print_rule_frequency_totals()

        print(f"{'=' * 25}Stream Processing Begins{'=' * 25}")
        events_by_time = self.build_stream_events_by_time()
        t_min = min(events_by_time.keys())
        t_max = max(events_by_time.keys()) + self.window + timedelta(minutes=1)
        t = t_min
        print(t_min, "<-->", t_max)
        loop = 1

        while t <= t_max:

            print(f"\n{'=' * 70}")
            print(f"Loop {loop}")
            print(f"Current Time : {t}")
            print(f"Window Start : {t - self.window}")

            window_start = t - self.window
            cutoff = window_start.timestamp()

            # --------------------------------------------------
            # 1. Expire observations outside the window
            # --------------------------------------------------

            x, y = self.jtms.expire_window(cutoff)

            # --------------------------------------------------
            # 2. Consume ALL events whose timestamp <= t
            # --------------------------------------------------

            events_to_process = []
            while events_by_time:

                next_timestamp = min(events_by_time)
                if next_timestamp >= t:
                    break

                events_to_process.extend(events_by_time.pop(next_timestamp))

            # --------------------------------------------------
            # 3. Add newly arrived stream triples
            # --------------------------------------------------

            if events_to_process:

                current_triples = []
                for event in events_to_process:
                    current_triples.extend(event.triples)

                self.jtms.load_premises(
                    current_triples,
                    timestamp=t.timestamp()
                )

                print(
                    f"Added {len(current_triples)} triples "
                    f"from {len(events_to_process)} events."
                )

            else:
                print("No new events.")

            # --------------------------------------------------
            # 3. Statistics
            # --------------------------------------------------

            history.add_entry(
                loop=loop,
                current_time=t,
                window_start=t - self.window,
                window_expiry=t - self.window,
                in_set_size=len(self.jtms.in_set),
                input_facts=len(self.jtms.input_lookup),
                inferred_facts=len(self.jtms.inferred_facts),
                justification_size=len(self.jtms.justifications)
            )

            print(f"Current IN-set size       : {len(self.jtms.in_set)}")
            print(f"Input facts               : {len(self.jtms.input_lookup)}")
            print(f"Inferred facts            : {len(self.jtms.inferred_facts)}")
            print(f"Current justification size: {len(self.jtms.justifications)}")

            history.print_rule_frequency_totals()
            history.reset_rule_counts()

            t += timedelta(minutes=1)
            loop += 1


    def execute_query(self, queryPath = DEFAULT_QUERY):
        query = Path(queryPath).read_text(encoding="utf-8")

        results = self.static_graph.query(query) # Execute it against the in-memory RDFLib graph

        df = pd.DataFrame(
            [[str(value) if value is not None else None for value in row] for row in results],
            columns=[str(var) for var in results.vars],
        )
        return df

    def local_name(self, uri):
        """Return the final part of a URI."""
        uri = str(uri)
        return uri.rsplit("/", 1)[-1].rsplit("#", 1)[-1]

    def get_value(self, subject, predicate):
        """Get an RDF value and convert literals to Python values."""
        value = self.static_graph.value(subject, predicate, default=None)

        if value is None:
            return None
        if isinstance(value, Literal):
            return value.toPython()

        return self.local_name(value)

    def transportation_segment(self):
        rows = []

        for subject in self.static_graph.subjects(RDF.type, EX.PlannedSegment):
            rows.append({
                "plan": self.local_name(subject),
                "line": self.get_value(subject, EX.onLine),
                "from_stop": self.get_value(subject, EX.fromStop),
                "to_stop": self.get_value(subject, EX.toStop),
                "duration": self.get_value(subject, EX.duration)
            })

        # Build pandas DataFrame
        df = pd.DataFrame(rows)
        # df.to_csv("plan.csv")
        return df