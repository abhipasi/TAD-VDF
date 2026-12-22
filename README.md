# TAD-VDF

Runtime detection of timing manipulation and view-change abuse in VDF-paced proof-of-stake BFT consensus.

## Reproduce the reported summaries

Use Python 3.10 or later from the repository root. No cloud access, model training or third-party packages are needed for this check.

```sh
python reproducibility/v2/verify_results.py
```

The [version 2 guide](reproducibility/v2/README.md) describes the evidence, checks and limitations. The [frozen implementation](reproducibility/v2/primary/) produced the December campaign. The top-level source tree and [earlier guide](README-legacy.md) remain available for historical comparisons. Their scenario implementations and results can differ.

## Results and scope

Across nine simulated attack scenarios, mean attribution F1 was 0.8629 for TAD-VDF and 0.8912 for a five-feature One-Class SVM. The latter raised 614 benign validator-round flags across 60 benign runs. TAD-VDF raised none in those runs. Both methods raised substantial numbers of benign flags in a separate [synthetic disturbance study](reproducibility/v2/results/disturbances/Results.md).

The simulator models VDF timing. These results do not validate a production client or a live cryptographic VDF deployment.

## Citation and licensing

See [CITATION.cff](CITATION.cff) for software attribution and [LICENSE](LICENSE) for the software licence. Cite the specific version used. The [changelog](CHANGELOG.md) distinguishes the earlier release from this package.
