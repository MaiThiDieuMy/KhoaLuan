# Candidate Weather MOS model card

## Identity

- Candidate version:
- Training run date and Kaggle notebook URL:
- Git revision / package checksum:
- Scikit-learn version:
- Random seed:

## Version change contract

- Previous version:
- Component/model changed:
- Before:
- After:
- Scientific basis (authors, title, DOI/URL, and the exact claim supported):
- Metrics expected to improve:
- Metrics that must not regress:
- Actual result on the frozen cohort:
- Prospective result on unseen Open Data--ERA5:
- Final disposition: `ACCEPTED`, `REJECTED`, or `NOT_EVALUATED`

An expected improvement is a hypothesis, not a result. Fill the actual result
from machine-generated evaluation outputs and mark missing evidence
`NOT_EVALUATED`; never infer success from a cited paper alone.

## Data and split

- Gold dataset manifest checksum:
- Source: TIGGE forecast / ERA5 reference:
- Available monthly partitions and missing periods:
- Train, validation, test issue-time ranges:
- Embargo hours and proof of no overlapping valid times:
- Frozen historical test predictions used as training labels: **No**

## Rain candidate

- Event definitions: ERA5 `tp >= 0.1/1/5/10 mm/6 h`.
- Selected occurrence model per threshold:
- Isotonic calibration block and monotonic-probability projection:
- Nested binary-decision verification:
- Amount model and transform:
- Occurrence sample weighting per threshold:
- Deterministic amount route (`hard_gate` or `probability_mean`) and RAW blend:
- Deterministic amount candidate/RAW weight selected per lead from validation:
- Validation proof that selected weight does not regress both RMSE and MAE per lead:
- Probability threshold selected only from validation, per event head:
- Threshold CSI/ETS/frequency-bias objective:
- Source-packing sensitivity variants evaluated:

## Evaluation

For RAW, existing MOS when independently available, and candidate report N,
POD, FAR, CSI, ETS, precision/recall, Brier/reliability and amount MAE/RMSE/Bias
at 0.1/1/5/10 mm/6 h, by lead and season. Mark zero-event heavy-rain strata
`NOT_VALIDATED`; do not substitute a score of zero for evidence.

## Operational limitations

This artifact is a candidate only. Historical TIGGE skill is not operational
Open Data IFS skill. It must pass separate source-QC and prospective Open
Data--ERA5 evaluation, feature/unit compatibility, latency/memory checks, and
an explicit release review before any registration or promotion.

If the candidate design was changed after inspecting an earlier model on the
same historical test period, label that period a development benchmark and use
a later, untouched prospective cohort for the final release claim.
