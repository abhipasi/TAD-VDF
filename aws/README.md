# AWS Deployment for TAD-VDF Publication Sweep

Runs the full 16-config publication sweep (16 configs × 25 seeds each =
400 simulator runs) across parallel EC2 spot instances in ~40-90 minutes
at ~$0.50-$1.00 total cost. Uses the two-phase publication runner with
frozen calibration bundles per config.

## One-time setup

All commands assume Ubuntu / WSL2 and an AWS account with an IAM user
that has EC2 and S3 permissions. Run these once; you can reuse them
for every future sweep.

### 1. Install and configure the AWS CLI

```bash
sudo apt install -y awscli
aws configure
# Enter: AWS Access Key ID, Secret Access Key, region (us-east-1), output (json)
```

### 2. Pick a region and set environment variables

```bash
export TAD_VDF_REGION=us-east-1
export TAD_VDF_S3_BUCKET=tad-vdf-paper-$(date +%Y%m%d)
```

The bucket name must be globally unique — the timestamp suffix
guarantees that.

### 3. Create an S3 bucket

```bash
aws s3 mb "s3://${TAD_VDF_S3_BUCKET}" --region "${TAD_VDF_REGION}"
```

### 4. Create an SSH keypair (for debugging failed workers)

```bash
export TAD_VDF_KEY_NAME=tad-vdf
aws ec2 create-key-pair --key-name "${TAD_VDF_KEY_NAME}" \
    --region "${TAD_VDF_REGION}" \
    --query 'KeyMaterial' --output text > ~/.ssh/${TAD_VDF_KEY_NAME}.pem
chmod 400 ~/.ssh/${TAD_VDF_KEY_NAME}.pem
```

### 5. Create VPC subnet + security group

```bash
# Get the default VPC
export VPC=$(aws ec2 describe-vpcs --region "${TAD_VDF_REGION}" \
    --filters Name=isDefault,Values=true \
    --query 'Vpcs[0].VpcId' --output text)

# Pick a subnet in that VPC
export TAD_VDF_SUBNET=$(aws ec2 describe-subnets --region "${TAD_VDF_REGION}" \
    --filters Name=vpc-id,Values=$VPC \
    --query 'Subnets[0].SubnetId' --output text)

# Create a security group and allow SSH from your IP
export TAD_VDF_SG=$(aws ec2 create-security-group --region "${TAD_VDF_REGION}" \
    --group-name tad-vdf --description "TAD-VDF workers" --vpc-id $VPC \
    --query 'GroupId' --output text)

aws ec2 authorize-security-group-ingress --region "${TAD_VDF_REGION}" \
    --group-id $TAD_VDF_SG --protocol tcp --port 22 \
    --cidr $(curl -s ifconfig.me)/32
```

### 6. Create IAM instance profile for workers

Workers need permission to write results to S3 and to terminate
themselves when done. Create this once:

```bash
# Trust policy for EC2
cat > /tmp/trust-policy.json <<'EOF'
{
  "Version": "2012-10-17",
  "Statement": [{
    "Effect": "Allow",
    "Principal": {"Service": "ec2.amazonaws.com"},
    "Action": "sts:AssumeRole"
  }]
}
EOF

# Permissions policy
cat > /tmp/worker-policy.json <<EOF
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": ["s3:GetObject", "s3:PutObject", "s3:ListBucket"],
      "Resource": [
        "arn:aws:s3:::${TAD_VDF_S3_BUCKET}",
        "arn:aws:s3:::${TAD_VDF_S3_BUCKET}/*"
      ]
    },
    {
      "Effect": "Allow",
      "Action": ["ec2:TerminateInstances"],
      "Resource": "*"
    }
  ]
}
EOF

# Create role + attach policy + wrap in instance profile
aws iam create-role --role-name tad-vdf-worker \
    --assume-role-policy-document file:///tmp/trust-policy.json
aws iam put-role-policy --role-name tad-vdf-worker \
    --policy-name tad-vdf-worker-policy \
    --policy-document file:///tmp/worker-policy.json
aws iam create-instance-profile --instance-profile-name tad-vdf-worker
aws iam add-role-to-instance-profile \
    --instance-profile-name tad-vdf-worker --role-name tad-vdf-worker

# IAM propagation takes ~10 seconds — wait before launching
sleep 15
```

### 7. Save the environment variables

Add these to `~/.bashrc` so future sweeps just need `source ~/.bashrc`:

```bash
cat >> ~/.bashrc <<EOF

# TAD-VDF AWS deployment
export TAD_VDF_REGION=${TAD_VDF_REGION}
export TAD_VDF_S3_BUCKET=${TAD_VDF_S3_BUCKET}
export TAD_VDF_KEY_NAME=${TAD_VDF_KEY_NAME}
export TAD_VDF_SG=${TAD_VDF_SG}
export TAD_VDF_SUBNET=${TAD_VDF_SUBNET}
EOF
```

## Launching a sweep

Assuming you've done the one-time setup above:

```bash
cd ~/TAD_VDF/tad-vdf
./aws/deploy.sh --n-workers 16 --n-calib-seeds 10 --n-test-seeds 15
```

This assigns one config per worker (16 configs → 16 workers, each runs a
full calibration + test for its config). Runtime: ~40-45 minutes.

For a cheaper run with fewer workers (2 configs per worker, ~90 minutes):

```bash
./aws/deploy.sh --n-workers 8 --n-calib-seeds 10 --n-test-seeds 15
```

For a quick pilot run to test the pipeline before spending real cost:

```bash
./aws/deploy.sh --n-workers 4 --n-calib-seeds 3 --n-test-seeds 3
```

The script prints the `RUN_ID` (e.g. `tad-vdf-20260712-143022`). Save it.

## Monitoring

Spot fulfilment (workers might take 1-2 minutes to start):

```bash
aws ec2 describe-spot-instance-requests --region $TAD_VDF_REGION \
    --query 'SpotInstanceRequests[?State==`active`].[InstanceId,State,LaunchedAvailabilityZone]' \
    --output table
```

SSH into a running worker to watch progress:

```bash
aws ec2 describe-instances --region $TAD_VDF_REGION \
    --filters Name=instance-state-name,Values=running \
    --query 'Reservations[].Instances[].[InstanceId,PublicDnsName]' --output table

ssh -i ~/.ssh/${TAD_VDF_KEY_NAME}.pem ubuntu@<public-dns>
sudo tail -f /var/log/tad-vdf-run.log
```

Look for lines like `seed=5007 F1=0.891 ...` — those are per-test-seed
results streaming in.

## Fetching results

Workers self-terminate when done. Once no workers are running:

```bash
RUN_ID=tad-vdf-20260712-143022   # substitute yours

# Download everything
mkdir results-${RUN_ID}
aws s3 sync "s3://${TAD_VDF_S3_BUCKET}/${RUN_ID}/results/" ./results-${RUN_ID}/

# Merge per-worker dirs (each worker uploaded to worker-N/)
mkdir results-merged
for d in results-${RUN_ID}/worker-*/; do cp -r $d/* results-merged/; done

# Aggregate with CIs and paired significance tests
python scripts/analyze.py results-merged/
python scripts/plot_figures.py results-merged/ --out figures/

# The numbers to put in the paper come from:
cat results-merged/aggregate_with_ci.csv
cat results-merged/paired_significance.csv
```

## Cost estimate

| Setup | Wall-clock | Workers | Cost estimate |
|-------|-----------|---------|---------------|
| Pilot (4 workers, 3+3 seeds) | ~15 min | 4 × c6i.xlarge | ~$0.05 |
| Publication sweep (16 workers, 10+15 seeds) | ~40 min | 16 × c6i.xlarge | ~$0.60 |
| Publication sweep (8 workers, 10+15 seeds) | ~90 min | 8 × c6i.xlarge | ~$0.70 |
| Extended sensitivity study (16 workers, 20+30 seeds) | ~90 min | 16 × c6i.xlarge | ~$1.40 |

Prices are approximate spot rates for `c6i.xlarge` in `us-east-1`
(~$0.06/hr on-demand, typically $0.02-0.04/hr on spot). Actual cost
depends on spot market at time of launch.

## Troubleshooting

**Spot requests stuck in `pending-fulfillment` for >5 minutes.**
Spot capacity may be tight in your AZ. Cancel and retry with a higher
`--spot-price` (e.g. `--spot-price 0.20`) or try a different region.

**Worker terminated before finishing.**
Spot interruption. Check S3 for partial results — anything the worker
managed to upload before termination is still there. Relaunch just the
missing configs by editing `configs/` to only include those and
re-running `deploy.sh`.

**Worker never uploaded anything.**
Usually an IAM permission issue. SSH in (if still running) and check
`sudo tail -100 /var/log/tad-vdf-provision.log` and `/var/log/tad-vdf-run.log`.
The most common cause is that the `tad-vdf-worker` IAM role didn't
propagate before the worker booted — wait longer between step 6 and
launching, or re-run `deploy.sh`.

**Bucket already exists error.**
S3 bucket names are globally unique. Use a different suffix — the
setup uses a date-based suffix but if you've already used today's date,
add hours: `TAD_VDF_S3_BUCKET=tad-vdf-paper-$(date +%Y%m%d-%H%M)`.

## Teardown

The workers self-terminate on completion, so nothing lingers. To clean
up long-term costs:

```bash
# Delete the S3 bucket (after downloading results!)
aws s3 rb "s3://${TAD_VDF_S3_BUCKET}" --force

# Delete IAM role and instance profile (only if you're done with TAD-VDF)
aws iam remove-role-from-instance-profile \
    --instance-profile-name tad-vdf-worker --role-name tad-vdf-worker
aws iam delete-instance-profile --instance-profile-name tad-vdf-worker
aws iam delete-role-policy --role-name tad-vdf-worker --policy-name tad-vdf-worker-policy
aws iam delete-role --role-name tad-vdf-worker
```

The security group and keypair have no standing cost — you can leave
them for future runs.
