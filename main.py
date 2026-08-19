

from __future__ import annotations

import argparse
import pickle as pkl
from pathlib import Path
from datetime import timedelta

from stream_processor.JTMS_city_transportation import TransitStreamReasoner
from stream_processor.Baseline_DRed_city_transportation import BaselineTransitStreamReasoner
from dataset_utils.baseline_history import BaselineHistory
from dataset_utils.history import History

def run_jtms_stream_reasoner(args, include_core, include_axiomatic):
    history = History()
    reasoner = TransitStreamReasoner(
        window=timedelta(minutes=args.window_minutes),
        include_core= include_core,
        include_axiomatic= include_axiomatic,
        static_path=args.static_path,
        stream_path=args.stream_path,
        verbose=args.verbose,
        history=history,
        max_workers=args.max_workers
    )
    reasoner.run(history)

    with open(args.history_path, "wb") as f:
        pkl.dump(history, f)

def run_dred_stream_reasoner(args, include_core, include_axiomatic):
    history = BaselineHistory()
    reasoner = BaselineTransitStreamReasoner(
        window=timedelta(minutes=args.window_minutes),
        include_core= include_core,
        include_axiomatic= include_axiomatic,
        static_path=args.static_path,
        stream_path=args.stream_path,
        verbose=args.verbose,
        history=history,
        max_workers=args.max_workers
    )
    reasoner.run(history)

    with open(args.history_path, "wb") as f:
        pkl.dump(history, f)

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--static-path", type=Path)
    parser.add_argument("--stream-path", type=Path)
    parser.add_argument("--history-path", type=Path)
    parser.add_argument("--window-minutes", type=float, default=10)
    parser.add_argument("--max-workers", type=int, default=8)
    parser.add_argument("--verbose", action="store_true")
    parser.add_argument("--include-std-rules", action="store_true")
    parser.add_argument("--run-jtms-engine", action="store_true")
    parser.add_argument("--run-baseline-engine", action="store_true")
    args = parser.parse_args()

    if args.run_jtms_engine:
        if args.include_std_rules:
            run_jtms_stream_reasoner(args, include_core = True, include_axiomatic = True)
        else:
            run_jtms_stream_reasoner(args, include_core = False, include_axiomatic = False)

    if args.run_baseline_engine:
        if args.include_std_rules:
            run_dred_stream_reasoner(args, include_core = True, include_axiomatic = True)
        else:
            run_dred_stream_reasoner(args, include_core = False, include_axiomatic = False)


if __name__ == "__main__":
    main()
