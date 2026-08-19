
from rdflib import Graph
from concurrent.futures import ThreadPoolExecutor

from reasoning_rules.std_rules.std_rules import CORE_RULES, AXIOMATIC_RULES
from dataset_utils.baseline_history import BaselineHistory



class BaselineReasoner:
    """
    Forward-chaining reasoner with zero incremental machinery: every
    add/remove triggers a full from-scratch fixpoint recomputation.
    """

    def __init__(self, static_rules=None, streaming_rules=None, include_core = True, include_axiomatic=False,
                 max_iterations=100, verbose=True, max_workers=None, history=None):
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

        self.base_facts = {}    # Triple -> timestamp (None = static)
        self.in_set = set()     # current materialised closure (base + inferred)
        self.history = history if history is not None else BaselineHistory()

    # ------------------------------------------------------------ mutation
    def add_premise(self, triple, timestamp=None):
        """Assert a single base triple and fully rebuild the closure."""
        self.base_facts[triple] = timestamp
        self._rebuild()

    def load_premises(self, triples, is_static=False, timestamp=None):
        """Bulk-load base triples, rebuilding once at the end."""
        ts = None if is_static else timestamp
        for triple in triples:
            self.base_facts[triple] = ts
        self._rebuild(is_static)

    def retract_premise(self, triple):
        """
        Retract a single base triple (no-op if not currently asserted)
        and fully rebuild. Returns the set of triples that were IN
        before and are OUT afterwards.
        """
        if triple not in self.base_facts:
            # if self.verbose:
            #     print(f"{triple} is not an active premise; nothing to retract.")
            return set()

        before = set(self.in_set)
        del self.base_facts[triple]
        self._rebuild()
        dropped = before - self.in_set

        # if self.verbose:
        #     print(f"Retracted {triple}. {len(dropped)} triple(s) lost support and are now OUT.")
        return dropped

    def expire_window(self, cutoff):
        """
        Remove every base fact with timestamp < cutoff (static facts,
        timestamp None, never expire), then fully rebuild.

        Returns
        -------
        expired_premises : set[Triple]
        """
        # before = set(self.in_set)
        # dropped = 0
        expired_premises = {
            t for t, ts in self.base_facts.items()
            if ts is not None and ts < cutoff
        }

        if expired_premises:
            for t in expired_premises:
                del self.base_facts[t]
            self._rebuild()

            # dropped = before - self.in_set

            if self.verbose:
                print(
                    f"Window expiry (cutoff={cutoff})\n"
                    f"  Expired premises : {len(expired_premises)}\n"
                    # f"  Lost support     : {len(dropped)}"
                )
            return expired_premises#, dropped

        print(
                    f"Window expiry (cutoff={cutoff})\n"
                    "====No expired premises========\n"
        )
        return expired_premises

    # ------------------------------------------------------------ engine
    def _rebuild(self, is_static = False):
        """
        Recompute the entire materialised closure from self.base_facts
        by naive forward-chaining to a fixpoint. No state survives
        between calls other than base_facts itself -- every rule is
        re-applied against the full graph on every iteration.
        """
        self.in_set = set(self.base_facts.keys())
        rule_functions = self.static_rules if is_static else self.streaming_rules
        with ThreadPoolExecutor(max_workers=self.max_workers) as executor:
            for iteration in range(1, self.max_iterations + 1):
                current_graph = self._to_graph(self.in_set)
                size_before = len(self.in_set)
                if self.verbose:
                    in_set_before_calls = self.in_set  # stable reference until reassigned below


                futures = [(rule_name, executor.submit(rule_fn, current_graph)) for rule_name, rule_fn in rule_functions]
                for rule_name, future in futures:
                    results = future.result()
                    if self.verbose:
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
                    # for consequent, _antecedents in results:
                        if self.verbose:
                            self.history.record_new_triple(rule_name, consequent, in_set_before_calls)
                        self.in_set.add(consequent)

                size_after = len(self.in_set)
                # if self.verbose:
                #     print(f"[Naive] iteration {iteration}: IN-set {size_before} -> {size_after}")

                if size_after == size_before:
                    return iteration

        # if self.verbose:
        #     print("[Naive] Hit max_iterations without reaching a fixpoint.")
        return self.max_iterations

    @staticmethod
    def _to_graph(triples):
        g = Graph()
        for t in triples:
            g.add(t)
        return g

    # ------------------------------------------------------------ queries
    def is_in(self, triple):
        return triple in self.in_set

    def status(self, triple):
        # No UNKNOWN state is meaningful here since nothing is retained
        # once it drops out -- OUT and "never derived" are indistinguishable.
        return "IN" if triple in self.in_set else "OUT"

    def to_graph(self):
        """Return an rdflib.Graph containing exactly the currently-believed (IN) triples."""
        return self._to_graph(self.in_set)

