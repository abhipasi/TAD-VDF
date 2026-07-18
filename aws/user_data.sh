#!/bin/bash
# TAD-VDF EC2 provisioning. Runs once on instance boot.
set -euxo pipefail

# --- log to serial console so it's visible via aws ec2 get-console-output ---
exec > >(tee /var/log/tad-vdf-provision.log | logger -t tad-vdf -s 2>/dev/console) 2>&1

# --- system deps ---
apt-get update
apt-get install -y python3.11 python3.11-venv python3-pip git awscli tmux htop

# --- checkout code (the deploy script uploads the repo tarball first) ---
mkdir -p /opt/tad-vdf
if [[ -f /tmp/tad-vdf.tar.gz ]]; then
    tar -xzf /tmp/tad-vdf.tar.gz -C /opt/tad-vdf
elif [[ -n "${TAD_VDF_S3_URI:-}" ]]; then
    aws s3 cp "$TAD_VDF_S3_URI" /tmp/tad-vdf.tar.gz
    tar -xzf /tmp/tad-vdf.tar.gz -C /opt/tad-vdf
fi

# --- venv + deps ---
python3.11 -m venv /opt/tad-vdf/venv
source /opt/tad-vdf/venv/bin/activate
pip install --upgrade pip wheel
pip install -r /opt/tad-vdf/requirements.txt
pip install -e /opt/tad-vdf

echo "Provisioning complete."
