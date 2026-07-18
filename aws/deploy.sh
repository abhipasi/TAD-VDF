#!/bin/bash
# TAD-VDF publication-sweep launcher on AWS EC2 spot instances.
#
# Design: each config's calibration+test seeds run on ONE worker (they
# must — calibration bundle is shared across that config's test seeds).
# So we assign configs to workers, not individual (config, seed) pairs.
# With 16 configs and, say, 8 workers, each worker runs 2 configs.
#
# Runtime per config (10 calib + 15 test seeds = 25 sim runs of ~90s each):
#   ~40 minutes wall-clock per config.
# With 16 workers (one per config): ~40 minutes total.
# With 8 workers (2 configs each): ~80 minutes total.
# Cost at c6i.xlarge spot (~$0.06/hr): $0.50 – $1.00 total.
#
# Prerequisites (see aws/README.md for setup commands):
#   TAD_VDF_S3_BUCKET   S3 bucket for staging + results
#   TAD_VDF_REGION      AWS region (e.g. us-east-1)
#   TAD_VDF_KEY_NAME    SSH keypair name for debug SSH
#   TAD_VDF_SG          Security group ID allowing SSH from your IP
#   TAD_VDF_SUBNET      VPC subnet ID

set -euo pipefail

# --- defaults ---
N_WORKERS=16                          # one worker per config → fastest
INSTANCE_TYPE="c6i.2xlarge"           # 8 vCPUs, 16 GB RAM (was c6i.xlarge/8GB)
                                      # OOM safety margin worth the ~2x cost
AMI_ID=""                             # auto-resolved to Ubuntu 22.04 LTS
SPOT_PRICE="0.20"                     # bumped for larger instance
N_CALIB_SEEDS=10
N_TEST_SEEDS=15
CALIB_SEED_BASE=1000
TEST_SEED_BASE=5000

# --- parse args ---
while [[ $# -gt 0 ]]; do
    case $1 in
        --n-workers)       N_WORKERS=$2;              shift 2 ;;
        --instance-type)   INSTANCE_TYPE=$2;          shift 2 ;;
        --n-calib-seeds)   N_CALIB_SEEDS=$2;          shift 2 ;;
        --n-test-seeds)    N_TEST_SEEDS=$2;           shift 2 ;;
        --ami-id)          AMI_ID=$2;                 shift 2 ;;
        --spot-price)      SPOT_PRICE=$2;             shift 2 ;;
        *) echo "Unknown arg: $1" >&2; exit 1 ;;
    esac
done

: "${TAD_VDF_S3_BUCKET:?TAD_VDF_S3_BUCKET must be set}"
: "${TAD_VDF_REGION:?TAD_VDF_REGION must be set}"
: "${TAD_VDF_KEY_NAME:?TAD_VDF_KEY_NAME must be set}"
: "${TAD_VDF_SG:?TAD_VDF_SG must be set}"
: "${TAD_VDF_SUBNET:?TAD_VDF_SUBNET must be set}"

SCRIPT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"
REPO_ROOT="$( cd "$SCRIPT_DIR/.." && pwd )"
STAMP=$(date +%Y%m%d-%H%M%S)
RUN_ID="tad-vdf-${STAMP}"

# --- resolve config list ---
CONFIGS=($(ls "$REPO_ROOT/configs/"*.yaml | grep -v '_template' | sort))
N_CONFIGS=${#CONFIGS[@]}
if [[ $N_WORKERS -gt $N_CONFIGS ]]; then
    echo "Capping N_WORKERS from $N_WORKERS to $N_CONFIGS (one per config)."
    N_WORKERS=$N_CONFIGS
fi

echo "=== TAD-VDF publication deployment: ${RUN_ID} ==="
echo "  Workers:            ${N_WORKERS}"
echo "  Configs:            ${N_CONFIGS}"
echo "  Instance type:      ${INSTANCE_TYPE}"
echo "  Region:             ${TAD_VDF_REGION}"
echo "  S3 bucket:          ${TAD_VDF_S3_BUCKET}"
echo "  Calibration seeds:  ${N_CALIB_SEEDS} per config"
echo "  Test seeds:         ${N_TEST_SEEDS} per config"

# --- 1. Package and upload code ---
echo "[1/5] Packaging repo…"
cd "$REPO_ROOT"
tar --exclude=".git" --exclude="results*" --exclude="__pycache__" \
    --exclude="*.pyc" --exclude=".venv" --exclude=".pytest_cache" \
    -czf /tmp/tad-vdf.tar.gz .
aws s3 cp /tmp/tad-vdf.tar.gz "s3://${TAD_VDF_S3_BUCKET}/${RUN_ID}/tad-vdf.tar.gz" \
    --region "${TAD_VDF_REGION}"

# --- 2. Resolve AMI ---
if [[ -z "$AMI_ID" ]]; then
    echo "[2/5] Resolving latest Ubuntu 22.04 AMI…"
    AMI_ID=$(aws ec2 describe-images \
        --region "$TAD_VDF_REGION" \
        --owners 099720109477 \
        --filters "Name=name,Values=ubuntu/images/hvm-ssd/ubuntu-jammy-22.04-amd64-server-*" \
                  "Name=state,Values=available" \
        --query 'sort_by(Images, &CreationDate) | [-1].ImageId' \
        --output text)
    echo "  AMI:                ${AMI_ID}"
fi

# --- 3. Assign configs to workers ---
mkdir -p /tmp/tad-vdf-userdata
declare -a WORKER_CONFIGS
for i in $(seq 0 $((N_WORKERS - 1))); do
    WORKER_CONFIGS[$i]=""
done
for i in $(seq 0 $((N_CONFIGS - 1))); do
    W=$((i % N_WORKERS))
    cfg_name=$(basename "${CONFIGS[$i]}")
    if [[ -z "${WORKER_CONFIGS[$W]}" ]]; then
        WORKER_CONFIGS[$W]="$cfg_name"
    else
        WORKER_CONFIGS[$W]="${WORKER_CONFIGS[$W]} $cfg_name"
    fi
done

echo "[3/5] Assignment:"
for i in $(seq 0 $((N_WORKERS - 1))); do
    echo "  Worker ${i}: ${WORKER_CONFIGS[$i]}"
done

# --- 4. Launch spot instances ---
echo "[4/5] Launching ${N_WORKERS} spot instances…"
for i in $(seq 0 $((N_WORKERS - 1))); do
    UD_FILE="/tmp/tad-vdf-userdata/worker-${i}.sh"
    cat > "$UD_FILE" <<EOS
#!/bin/bash
set -euxo pipefail
exec > >(tee /var/log/tad-vdf-provision.log | logger -t tad-vdf -s 2>/dev/console) 2>&1

# System deps
apt-get update
apt-get install -y python3.11 python3.11-venv python3-pip git awscli

# Fetch code
mkdir -p /opt/tad-vdf
aws s3 cp s3://${TAD_VDF_S3_BUCKET}/${RUN_ID}/tad-vdf.tar.gz /tmp/tad-vdf.tar.gz \
    --region ${TAD_VDF_REGION}
tar -xzf /tmp/tad-vdf.tar.gz -C /opt/tad-vdf

# Python env
python3.11 -m venv /opt/tad-vdf/venv
source /opt/tad-vdf/venv/bin/activate
pip install --upgrade pip wheel
pip install -r /opt/tad-vdf/requirements.txt
pip install -e /opt/tad-vdf

# Run assigned configs
cd /opt/tad-vdf
mkdir -p /opt/tad-vdf/results
for cfg in ${WORKER_CONFIGS[$i]}; do
    echo "=== Running \$cfg ==="
    python scripts/run_publication.py "configs/\$cfg" \\
        --calib-seeds ${N_CALIB_SEEDS} \\
        --test-seeds ${N_TEST_SEEDS} \\
        --calib-seed-base ${CALIB_SEED_BASE} \\
        --test-seed-base ${TEST_SEED_BASE} \\
        --output-dir /opt/tad-vdf/results 2>&1 | tee -a /var/log/tad-vdf-run.log
done

# Upload results
aws s3 sync /opt/tad-vdf/results \\
    s3://${TAD_VDF_S3_BUCKET}/${RUN_ID}/results/worker-${i}/ \\
    --region ${TAD_VDF_REGION}

# Self-terminate
INSTANCE_ID=\$(curl -s http://169.254.169.254/latest/meta-data/instance-id)
aws ec2 terminate-instances --instance-ids \$INSTANCE_ID --region ${TAD_VDF_REGION}
EOS

    RESPONSE=$(aws ec2 request-spot-instances \
        --region "$TAD_VDF_REGION" \
        --spot-price "$SPOT_PRICE" \
        --instance-count 1 \
        --type "one-time" \
        --launch-specification "{
            \"ImageId\": \"$AMI_ID\",
            \"InstanceType\": \"$INSTANCE_TYPE\",
            \"KeyName\": \"$TAD_VDF_KEY_NAME\",
            \"SubnetId\": \"$TAD_VDF_SUBNET\",
            \"SecurityGroupIds\": [\"$TAD_VDF_SG\"],
            \"IamInstanceProfile\": {\"Name\": \"tad-vdf-worker\"},
            \"UserData\": \"$(base64 -w0 $UD_FILE)\"
        }" \
        --query 'SpotInstanceRequests[0].SpotInstanceRequestId' --output text)
    echo "  Worker ${i}: spot request ${RESPONSE}"
done

# --- 5. Manifest + next steps ---
echo "[5/5] Saving run manifest…"
cat > /tmp/manifest-${RUN_ID}.json <<EOF
{
  "run_id": "${RUN_ID}",
  "n_workers": ${N_WORKERS},
  "n_configs": ${N_CONFIGS},
  "instance_type": "${INSTANCE_TYPE}",
  "region": "${TAD_VDF_REGION}",
  "s3_bucket": "${TAD_VDF_S3_BUCKET}",
  "n_calib_seeds": ${N_CALIB_SEEDS},
  "n_test_seeds": ${N_TEST_SEEDS},
  "started_at": "$(date -u +%Y-%m-%dT%H:%M:%SZ)"
}
EOF
aws s3 cp /tmp/manifest-${RUN_ID}.json \
    "s3://${TAD_VDF_S3_BUCKET}/${RUN_ID}/manifest.json" \
    --region "$TAD_VDF_REGION"

echo ""
echo "=== Deployment initiated: ${RUN_ID} ==="
echo ""
echo "Monitor spot fulfilment:"
echo "  aws ec2 describe-spot-instance-requests --region ${TAD_VDF_REGION} \\"
echo "      --query 'SpotInstanceRequests[?contains(LaunchSpecification.UserData, \\\`${RUN_ID}\\\`)]'"
echo ""
echo "SSH into a running worker to watch progress:"
echo "  aws ec2 describe-instances --region ${TAD_VDF_REGION} \\"
echo "      --filters Name=instance-state-name,Values=running \\"
echo "      --query 'Reservations[].Instances[].[InstanceId,PublicDnsName]'"
echo "  ssh -i ~/.ssh/${TAD_VDF_KEY_NAME}.pem ubuntu@<public-dns>"
echo "  sudo tail -f /var/log/tad-vdf-run.log"
echo ""
echo "When done (all workers self-terminate), fetch results:"
echo "  mkdir results-${RUN_ID}"
echo "  aws s3 sync s3://${TAD_VDF_S3_BUCKET}/${RUN_ID}/results/ ./results-${RUN_ID}/"
echo ""
echo "Merge per-worker directories:"
echo "  mkdir results-merged"
echo "  for d in results-${RUN_ID}/worker-*/; do cp -r \$d/* results-merged/; done"
echo ""
echo "Aggregate:"
echo "  python scripts/analyze.py results-merged/"
echo "  python scripts/plot_figures.py results-merged/ --out figures/"
echo ""
echo "Expected wall-clock: ~40-45 minutes per worker (2 configs = ~90 min)"
echo "Expected cost:       ~\$0.50 - \$1.00 total"
