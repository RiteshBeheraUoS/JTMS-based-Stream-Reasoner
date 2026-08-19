#!/bin/bash -l
#SBATCH -p ecsstudents_l4
#SBATCH --account=ecsstudents
#SBATCH --mem=32G
#SBATCH --gres=gpu:1
#SBATCH --nodes=1
#SBATCH -c 4
#SBATCH --mail-type=ALL
#SBATCH --mail-user=rkb1u25@soton.ac.uk
#SBATCH --time=06:00:00
#SBATCH --output=/home/rkb1u25/JTMS-based-Stream-Reasoner/logs/slurm-%j.out
#SBATCH --error=/home/rkb1u25/JTMS-based-Stream-Reasoner/logs/slurm-%j.err

echo "=== Job started at $(date) ==="

PROJECT_DIR="$HOME/JTMS-based-Stream-Reasoner"

# Ensure logs dir exists
mkdir -p "$HOME/logs"
mkdir -p "$PROJECT_DIR/results"

# Load conda
source /iridisfs/ixsoftware/conda/miniconda-py3/etc/profile.d/conda.sh
conda activate rkb_pyEnv

# ---------------------------------------------------------------------------
# Paths — edit these to change input/output locations
# ---------------------------------------------------------------------------

echo "=== Checking script ==="
ls "$PROJECT_DIR/main.py"

echo "=== Checking datasets ==="
ls -lh "$PROJECT_DIR/city_transit_dataset_background.ttl"
ls -lh "$PROJECT_DIR/city_transit_dataset_stream.ttl"

echo "Starting OCR pipeline..."


python "$PROJECT_DIR/main.py" \
    --static-path "$PROJECT_DIR/city_transit_dataset_background.ttl" \
    --stream-path "$PROJECT_DIR/city_transit_dataset_stream.ttl" \
    --history-path "$PROJECT_DIR/results/baseline_history_with_std_rules.pkl" \
    --max-workers 8 \
    --window-minutes 10 \
    --verbose \
    --include-std-rules \
    --run-baseline-engine     

echo "=== Job finished at $(date) ==="



