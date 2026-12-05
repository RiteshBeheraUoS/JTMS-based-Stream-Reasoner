Below are the files related to the code required to reproduce this project:

1. The complete project source code is provided as `.py` files within the `Source_Code` folder.
2. Project Result Demonstration file included as `Demo.ipynb` file.
3. The semantic datasets used to represent the city transport network are provided as Turtle (`.ttl`) files:
   1. Background Knowledge Base – `city_transit_dataset_background.ttl`
   2. Streaming Sensor Observations – `city_transit_dataset_stream.ttl`
4. The results generated during the evaluation of the proposed model are provided within the `results` folder.

## Codebase Structure

```text
Source Code/
 main.py                                      # entry point: runs example dataset through both
                                                 the stream reasoners for evaluation
 config.sh                                    # shell scripts: IRIDIS remote system configuration
 dataset_utils/
   baseline_history.py                        # utilities for baseline history tracking
   core.py                                    # core dataset handling functions
   history.py                                 # history data structures and loaders
 reasoning_model/
   DRed.py                                    # DRed reasoning model implementation
   JTMS.py                                    # JTMS-based reasoning module
 reasoning_rules/
   custom_rules/                              # user-defined/custom inference rules
   std_rules/                                 # standard/built-in inference rules
 stream_processor/
    Baseline_DRed_city_transportation.py      # Baseline DRed stream processor for city transportation
    JTMS_city_transportation.py               # JTMS-based stream processor for city transportation
```
