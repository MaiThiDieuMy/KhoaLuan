# Experiment report
Full eligible rows: {'train': 10024560, 'valid': 2411640, 'test': 2759400}
Chosen params: {'learning_rate': 0.05, 'max_iter': 500, 'max_leaf_nodes': 31, 'min_samples_leaf': 250, 'l2_regularization': 20.0}
No test-driven tuning. Scores reference ERA5; native units must be checked against upstream contract.
Raw/mean-bias/ridge/ungated/operational evaluated on identical full test rows.
Permutation importance uses validation sample; bootstrap uses all test rows with approximate 30-day blocks.
- 10u: n=394,200, MAE=0.887952, RMSE=1.24574, RMSE skill=18.74%, gate=True
- 10v: n=394,200, MAE=1.01601, RMSE=1.50573, RMSE skill=16.18%, gate=True
- 2d: n=394,200, MAE=0.838801, RMSE=1.14091, RMSE skill=14.61%, gate=True
- 2t: n=394,200, MAE=0.864105, RMSE=1.16002, RMSE skill=33.39%, gate=True
- ssr: n=394,200, MAE=647840, RMSE=1.19441e+06, RMSE skill=13.53%, gate=True
- str: n=394,200, MAE=180003, RMSE=236858, RMSE skill=25.22%, gate=True
- tp: n=394,200, MAE=1.25538, RMSE=2.7088, RMSE skill=32.53%, gate=True

Limits: unknown physical-unit contract; missing monthly partitions; ERA5 not station truth; no calibrated uncertainty; upper-air ablation shares full-model hyperparameters (not separately tuned); one chronological test year.