

from collections import defaultdict
import heapq
from datetime import datetime
from rdflib import Graph
from concurrent.futures import ThreadPoolExecutor

from reasoning_rules.std_rules.std_rules import CORE_RULES, AXIOMATIC_RULES
from dataset_utils.history import History
from dataset_utils.core import InputFact, InferredFact, Antecedent, Justification

class JTMS:
    """
    A justification-based truth maintenance system over RDF triples.
    """

    def __init__(self, static_rules=None, streaming_rules=None, include_core = True, include_axiomatic=False,
                 max_iterations=100, verbose=False, max_workers=None, history=None):

        self.static_rules = static_rules if static_rules is not None else CORE_RULES
        self.streaming_rules = streaming_rules if streaming_rules is not None else CORE_RULES
        if include_core:
            self.static_rules += CORE_RULES
            self.streaming_rules += CORE_RULES
        if include_axiomatic:
            self.static_rules += AXIOMATIC_RULES
            self.streaming_rules += AXIOMATIC_RULES

        self.max_iterations = max_iterations
        self.verbose = verbose
        if max_workers is not None and max_workers < 1:
            raise ValueError("max_workers must be at least 1 or None")
        self.max_workers = max_workers

        self.history = history if history is not None else History()

        # self.input_facts = set()                    # set[InputFact]
        self.input_heap = []                           # (timestamp, counter, InputFact)
        self.input_lookup = {}                         # Triple -> InputFact
        self._counter = 0
        self.inferred_facts = set()                    # set[InferredFact]
        self.justifications = defaultdict(set)      # Triple -> set[Justification]
        self.just_heap = []                             # Justification time heap
        self.in_set = set()                         # supported RDF triples



        # ------------------------------------------------------- input facts
    def add_premise(self, triple, timestamp=None):
        """Assert a triple as a base fact and propagate forward-chaining.
        `timestamp` defaults to `self.clock()` if not given explicitly
        (e.g. when replaying a stream with known arrival times)."""
        ts = timestamp
        # self.input_facts.add(InputFact(triple, timestamp=ts))
        fact = InputFact(triple, timestamp=ts)
        heapq.heappush(
            self.input_heap,
            (ts if ts is not None else float("inf"), # Use +inf for static (ts is None) so they are last in a min-heap
             self._counter,
             fact)
        )
        self._counter += 1
        self.input_lookup[triple] = fact

        self._recompute()
        self._forward_chain()

    def load_premises(self, triples,is_static=False, timestamp:float =None):
        """Bulk-load many input facts (all stamped with the same
        timestamp unless you call add_premise individually), then run
        forward chaining once."""
        ts =  None if is_static else timestamp #     timestamp if timestamp is not None else (None if is_static else self.clock())
        # print("load_premises -->", ts)
        for triple in triples:
            # self.input_facts.add(InputFact(triple, timestamp=ts))
            fact = InputFact(triple, timestamp=ts)

            heapq.heappush(
                self.input_heap,
                (ts if ts is not None else float("inf"), # Use +inf for static (ts is None) so they are last in a min-heap
                 self._counter,
                 fact)
            )

            self._counter += 1
            self.input_lookup[triple] = fact
        self._recompute(is_static = is_static, timestamp = ts)
        self._forward_chain(is_static = is_static, timestamp = ts)

    def retract_premise(self, triple):
        """
        Retract a previously-asserted premise. Any triple whose ONLY
        support depended (directly or transitively) on this premise
        automatically drops out of the belief set. Justification records
        themselves are kept (not deleted) -- they're just no longer
        satisfied, so if the premise is re-added later, dependents come
        back without re-running the rules.
        """
        if triple not in self.input_lookup:
            # if self.verbose:
            #     print(f"{triple} is not an active premise; nothing to retract.")
            return set()

        input_fact = self.input_lookup[InputFact(triple)]
        before = set(self.in_set)
        self.input_facts.discard(input_fact)
        self._recompute()
        after = self.in_set
        dropped = before - after
        # if self.verbose:
        #     print(f"Retracted {triple}. {len(dropped)} triple(s) lost support and are now OUT.")
        return dropped

    def expire_window(self, cutoff, prune_empty=True):
        """
        Remove all premises and justifications older than 'cutoff', then
        rebuild the belief set.

        Returns
        -------
        expired_premises : set[Triple]
            Premise triples removed from the window.

        dropped_triples : set[Triple]
            Triples that were IN before expiry but are OUT afterwards.
        """

        before = set(self.in_set)

        # ---------------------------------------------------------
        # 1. Remove expired input facts
        # ---------------------------------------------------------
        expired_premises = []
        while self.input_heap:

            ts, _, fact = self.input_heap[0]

            if ts >= cutoff:
                break

            heapq.heappop(self.input_heap)

            if self.input_lookup.get(fact.triple) == fact:
                expired_premises.append(self.input_lookup[fact.triple])
                del self.input_lookup[fact.triple]
        # ---------------------------------------------------------
        # 2. Remove expired justifications
        # ---------------------------------------------------------
        expired_justifications = 0
        empty_keys = []

        while self.just_heap:
            ts, _, triple, just = self.just_heap[0]
            if ts >= cutoff:
                break

            heapq.heappop(self.just_heap)
            expired_justifications += 1

            if just in self.justifications[triple]:
                self.justifications[triple].remove(just)

                if not self.justifications[triple]:
                    empty_keys.append(triple)
                    del self.justifications[triple]

        # ---------------------------------------------------------
        # 3. Rebuild belief set
        # ---------------------------------------------------------
        self._recompute()

        dropped = before - self.in_set

        if self.verbose:
            print(
                f"Window expiry ({datetime.fromtimestamp(cutoff)})\n"
                f"  Expired premises      : {len(expired_premises)}\n"
                f"  Expired justifications: {expired_justifications}\n"
                f"  Lost support          : {len(dropped)}"
            )

        return {f.triple for f in expired_premises}, dropped

    def _insert_justification(self, consequent, new_just, is_static = False):
        """
        Insert `new_just` into self.justifications[consequent], keeping
        the list sorted ascending by timestamp. Skips insertion (keeping
        the original, earlier-timestamped entry) if an equivalent
        justification -- same rule_name + antecedents -- is already
        present; equality here ignores timestamp (compare=False), so
        this is a direct list-based replacement for the old set's
        automatic dedup.
        """
        lst = self.justifications.setdefault(consequent, set()) #lst = self.justifications[consequent]

        if new_just in lst:
            return False

        lst.add(new_just)
        self._counter += 1
        heapq.heappush(self.just_heap,
                       ((float("inf") if new_just.timestamp is None else new_just.timestamp),
                        self._counter, consequent, new_just)
        )
        return True

    # ---------------------------------------------------------- engine
    def _recompute(self, is_static = False, timestamp:float|None = None):
        """
        Recompute the well-founded IN-set: start from active input facts and
        grow by repeatedly applying any justification whose antecedents
        are already all IN. This is what makes retraction correct and
        naturally rejects circular support.
        """
        in_set = set(self.input_lookup.keys())
        changed = True
        while changed:
            changed = False
            for triple, justs in self.justifications.items():
                if triple in in_set:
                    continue
                for j in justs:
                    if all(a.triple in in_set for a in j.antecedents):
                        # print(triple)
                        in_set.add(triple)
                        changed = True
                        break
        # print(is_static, timestamp, self.min_in_timestamp)
        self.in_set = in_set

    def _forward_chain(self, is_static = False, timestamp:float|None = None):
        """
        Run all rules against the current IN-graph, record any newly
        discovered justifications (stamped with the current clock value),
        recompute the IN-set, and repeat until the IN-set stops growing
        (a fixpoint). Only called when new input facts are added --
        retraction/eviction never needs new rule firings since our rules
        are monotonic (no negation).
        """
        rule_functions = self.static_rules if is_static else self.streaming_rules
        # print(rule_functions)
        with ThreadPoolExecutor(max_workers=self.max_workers) as executor:
            for iteration in range(1, self.max_iterations + 1):
                current_graph = self.to_graph()
                size_before = len(self.in_set)
                before_just = set()
                if self.verbose:
                    before_just = self.justifications.copy()
                futures = [
                    (rule_name, executor.submit(rule_fn, current_graph))
                    for rule_name, rule_fn in rule_functions
                ]
                for rule_name, future in futures:
                    results = future.result()
                    if self.verbose :
                        self.history.record_call(rule_name, results)#, in_set_before =self.in_set)
                    if results is None or not results:
                        continue

                    for item in results:
                        if item is None:
                            # print(f"ERROR: Rule returned None: {rule_name}")
                            # print("Results:", results)
                            continue

                        try:
                            consequent, antecedents = item
                        except (TypeError, ValueError):
                            print(f"ERROR: Invalid rule output from {rule_name}")
                            continue
                        ts = None if is_static else timestamp
                        self.inferred_facts.add(InferredFact(consequent, timestamp=ts))

                        self._insert_justification(
                            consequent,
                            Justification(
                                conclusion=consequent,
                                rule_name=rule_name,
                                antecedents=frozenset(Antecedent(t) for t in antecedents),
                                timestamp=ts,
                            ), is_static
                        )

                self._recompute(is_static = is_static, timestamp=timestamp)
                size_after = len(self.in_set)

                if size_after == size_before:
                    return iteration - 1
                else:
                    if self.verbose:
                        self.history.record_new_triple(before_just, self.justifications)

        return self.max_iterations

    # ---------------------------------------------------------- queries
    def is_in(self, triple):
        return triple in self.in_set

    def status(self, triple):
        if triple in self.in_set:
            return "IN"
        if triple in self.inferred_facts:
            return "OUT"
        return "UNKNOWN"

    def to_graph(self):
        """Return an rdflib.Graph containing exactly the currently-believed (IN) triples."""
        g = Graph()
        for t in self.in_set:
            g.add(t)
        return g

    def explain(self, triple, indent=0, seen=None):
        """
        Print a human-readable, timestamp-annotated justification tree
        for why `triple` is (or isn't) currently believed.
        """
        prefix = "  " * indent
        if seen is None:
            seen = set()

        if triple in seen:
            print(f"{prefix}{triple}  (already shown above)")
            return
        seen.add(triple)

        status = self.status(triple)
        if triple in self.inferred_facts: #InputFact(triple) in self.input_facts:
            match = self.input_lookup[triple]
            print(f"{prefix}{triple}  [IN -- asserted input fact @ t={match.timestamp}]")
            return

        justs = self.justifications.get(triple, [])

        if not justs:
            print(f"{prefix}{triple}  [{status} -- no justification on record]")
            return

        print(f"{prefix}{triple}  [{status}]")
        for j in justs:
            active = "satisfied" if all(a.triple in self.in_set for a in j.antecedents) else "NOT satisfied"
            print(f"{prefix}  <- via rule '{j.rule_name}' ({active}) @ t={j.timestamp}, requires:")
            for antecedent in j.antecedents:
                self.explain(antecedent.triple, indent + 2, seen)
