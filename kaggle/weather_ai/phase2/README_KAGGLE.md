# Phase 2 — Kaggle-first Weather AI

Trạng thái bàn giao: **PREPARED_FOR_KAGGLE**. Chưa chạy Kaggle, chưa có kết quả Kaggle được nghiệm thu. Local chỉ copy/hash/kiểm cấu trúc và unit tests nhẹ. Luồng: **local preparation → Kaggle training/evaluation/reporting → tải ZIP → local import/verification → research inference**. Luồng sản phẩm vẫn là `Weather + RAG + Farm Context → Decision Engine`.

Tuân thủ `docs/weather/WEATHER_AI_RESEARCH_REPORTING.md`. Dataset final ERA5 là retrospective perfect-initial-condition; `available_at` thực NOT_AVAILABLE. Không tự gắn nhãn operational hoặc forecast có skill 15 ngày.

## File và trách nhiệm

| File | Trách nhiệm |
|---|---|
| `prepare_kaggle_dataset.py` | Local: copy canonical payload và research context, source snapshot, SHA256, ZIP |
| `verify_kaggle_dataset.py` | Local/Kaggle: integrity, schema, 45 L/H/split configurations và boundary windows |
| `pipeline.py` | Safe ZIP, Kaggle install/checkpoints/orchestration/package, fail-closed import |
| `worker.py` | Chạy verification/training/evaluation/package trong subprocess của venv Kaggle, không nạp scientific packages vào kernel |
| `notebook.py` | Sinh lại `.ipynb` từ source và README; chỉ tạo JSON notebook, không execute cells |
| `inference.py` | Load research weights, causal features, schema checks, physical output và smoke |
| `weather_ai_phase2.ipynb` | Notebook tiếng Việt, 16 phần, Run All; không output mẫu |
| `requirements_kaggle.txt` | Các dependency đã pin; không chứa downloader dữ liệu |
| `config.json` | Protocol fit/selection/cohort/seed/hyperparameters đã chuẩn bị; resume không được thay đổi |
| `dataset_upload_manifest.json` | Manifest được sinh từ file thật và SHA256 ZIP |
| `../../../training/weather_ai_baseline/experiment.py` (từ repo root: `training/...`) | Baselines, features, 56 heads/trials, validation selection, chunked predictions, checkpoint cache |
| `training/weather_ai_baseline/evaluation.py` (repo root) | Metrics, paired origin-block bootstrap, CSV/300-DPI PNG, báo cáo tiếng Việt, reproduction |
| `tests/test_weather_ai_kaggle.py` | Local nhẹ: archives, security, manifest, notebook, causal input, import transaction và runtime gate |

Hai modules training/evaluation nằm trong ZIP tại đúng cây package repo; không cần copy code vào cell. Builder Phase 1 được snapshot nguyên byte, không chạy acquisition/build trên Kaggle. Không dùng Gold/TIGGE/MOS predictors.

Gói hiện tại **v5** bổ sung `wrapt==1.17.3` cho startup hook Kaggle và `worker_environment()` ép backend **Agg trước mọi child process**, gồm cả import probe. Kernel notebook giữ cấu hình hiển thị của nó. Gói v4 có thể sửa environment ngay theo cell ở phần Troubleshooting; không cần upload lại cho session v4 hiện tại.

## Chuẩn bị trên Windows

Từ repo root:

```powershell
python kaggle/weather_ai/phase2/prepare_kaggle_dataset.py
python kaggle/weather_ai/phase2/verify_kaggle_dataset.py .runtime/weather_ai_kaggle/phase2_upload_v5_20261122/payload
python -m pytest tests/test_weather_ai_kaggle.py -q
```

Output `.runtime/weather_ai_kaggle/phase2_upload_v5_20261122/weather_ai_phase2_input.zip`. Lệnh prepare từ chối thư mục đã tồn tại; muốn gói mới dùng `--output .runtime/weather_ai_kaggle/<new-id>`. Upload **chỉ ZIP input** lên Kaggle Dataset riêng tư; giữ `dataset_upload_manifest.json` cạnh ZIP local để đối chiếu. Không upload các experiment local trước đó. ZIP gồm 10 canonical payload files + manifest, raw-source hashes/lineage, source/config/tests, báo cáo Phase 0/1 và reporting bổ sung. Không có raw GRIB/NetCDF, secret, release production hoặc model local.

## Chạy notebook trên Kaggle

1. Tạo Kaggle Dataset riêng tư và upload `weather_ai_phase2_input.zip`. Lưu version Dataset đã upload.
2. Tạo Notebook bằng **Import Notebook**, chọn `weather_ai_phase2.ipynb`.
3. **Add Input** / attach Dataset vừa tạo. Sửa `INPUT_PATH` tại cell cấu hình đầu thành đường dẫn ZIP hoặc root đã giải nén dưới `/kaggle/input/...`. Notebook có auto-detect duy nhất một gói; nếu thiếu hoặc nhiều gói sẽ báo lỗi rõ.
4. Chọn **CPU**, accelerator **None**. LightGBM CPU mặc định 4 threads, không cần GPU. Notebook đo CPU/RAM/disk thực; cần tối thiểu 3 GiB RAM khả dụng và 8 GiB disk trống. Không tự giảm biến, lead hoặc ablation khi thiếu tài nguyên.
5. `INSTALL_DEPENDENCIES=True` tạo **venv riêng** dưới `/kaggle/working/weather_ai_runtime_v5/venv`, không thay NumPy/Pandas của notebook kernel. Bật **Internet** để cài binary wheels; không tải dữ liệu khí tượng/weights. Requirements tự chọn Python3.10–3.12 → NumPy1.26.4/Pandas2.1.4, Python3.13 → **NumPy2.2.6/Pandas2.2.3**. Chỉ dùng `--only-binary=:all:`; thiếu wheel thì dừng rõ, không compile source. Python3.14+ chưa được hỗ trợ. `INSTALL_DEPENDENCIES=False` chỉ dùng khi venv này đã setup và runtime lock khớp. `pip check` và import probe bằng interpreter sạch phải PASS trước data/model stages; lưu install report, library versions và logs. Notebook chỉ hiển thị CSV/PNG đã tạo; toàn bộ scientific computation ở worker venv.
6. Đặt ID mới `EXPERIMENT_ID`; `RUN_STAGE="all"`, `MAX_NEW_HEADS=None`, `CHECKPOINT_PATH=None` là chạy đầy đủ. Chọn **Save Version → Save & Run All** để lưu output; Run All interactive không tự thay thế bước lưu version. Theo [Kaggle Notebooks docs](https://www.kaggle.com/docs/notebooks), output nằm trong `/kaggle/working` và có thể attach lại làm input ở notebook sau. Quota thực tế cần xem trong tài khoản, không giả định thời gian đủ.
7. Sau thành công tải `/kaggle/working/weather_ai_phase2_results.zip` và `weather_ai_phase2_results_zip_checksum.json` ở tab Output của version đã lưu.

## Chạy theo nhóm và resume

Không đổi protocol khi resume. `MAX_NEW_HEADS=14`, `RUN_STAGE="train"` giới hạn 14 **head mới** mỗi session; các head đã fit được kiểm config/hash và dùng lại. Save & Run All xuất `<experiment_id>_checkpoint.zip` khi planned pause, hoặc `<experiment_id>_train_checkpoint.zip` khi train/prediction xong. Checkpoint không phải completed results, importer từ chối.

Attach output version trước bằng Add Input, đặt `CHECKPOINT_PATH` đến checkpoint ZIP dưới `/kaggle/input/...`, giữ **cùng EXPERIMENT_ID**, cùng Dataset/code. Run All tiếp tục trial và cache predictions, không giảm target/horizon hay bỏ challenger. Sau đủ 56 heads và predictions, chạy `RUN_STAGE="evaluate"` với checkpoint train; session này thực hiện full metrics/ablation/bootstrap/figures/reproduction và tạo checkpoint evaluate. Tiếp tục `RUN_STAGE="package"` với checkpoint evaluate để đóng gói. `all` thực hiện cả ba giai đoạn khi đủ quota.

Partial prediction files không có completion marker không được coi là kết quả. Kết thúc notebook có kiểm số stage đã xong. Hard kill/session timeout có thể mất phần đang xử lý; chỉ checkpoint ZIP đã Save Version và kiểm checksum mới dùng lại. Khi lỗi, giữ log/marker và checkpoint trial trước đó; không gọi lỗi chưa quan sát là model thất bại. Muốn đổi ngân sách fit/trials/features phải version code/config và ID mới trước khi xem test, không sửa checkpoint để vượt lock.

## Protocol nghiên cứu đã chuẩn bị

B0 persistence; B0_daily lặp bốn khoảng 6h gần nhất theo UTC hour; B1 climatology month/hour/grid từ unique complete train states trước 2024; B2 lead-conditioned direct LightGBM. L=4/8/28, H=1/4/12/28/60 được chấm từ cùng 60-step output, không nhân tensor theo H. Cùng intersection cohort 9.274/1.404/2.124 train/validation/test origins. Train origin trước 2024; validation từ 16/01/2024; test từ 16/01/2025 đến trước 01/07/2026; embargo 360h, history đã quan trắc được phép trùng, cross-split labels không trùng.

Ngân sách khai báo: 180.000 train case keys lấy mẫu không hoàn lại từ origin×lead×grid, 40.000 validation keys, seed 20261122, 2 trials/head, tối đa 160 rounds, patience20. Chọn trial theo validation-case MAE, L theo full validation MAE từng target; 42 main +14 ablation heads, giữ mọi challenger. Ablation lag-only/no-calendar dùng selected L/params/rounds, cùng cases. Test chỉ chấm sau selection lock. Cùng target/unit/grid/interval/origin giữa mọi model; no test tuning. B1 fit-support trước 2024 khác các B2 origin-train labels có thể vào embargo: ghi giới hạn, không che giấu hoặc gọi fit supports giống nhau.

MAE/RMSE/Bias có unit target, `e=forecast-reference`; skill `1-loss_model/loss_baseline`. Mưa ngưỡng 0.1/1/5/10 mm/6h có contingency/POD/FAR/CSI/ETS, denominator0→NOT_AVAILABLE. Paired bootstrap lấy block origin calendar 30/60 ngày, giữ grid/lead cùng origin, 1000 replicas, CI95% exploratory, không kết luận confirmatory significance/multiplicity-adjusted. Brier chỉ cho empirical B1 probabilities; probabilistic B2/CRPS NOT_AVAILABLE. Metrics theo split/target/lead/group/grid/month/calendar season; DJF/MAM/JJA/SON không tự là mùa khí hậu địa phương.

`tp` mm/6h, radiation J m⁻²/6h; giữ dấu `str`. Không tính tích lũy lại, không fill gap bằng0. Trees dùng physical X features; y transform/inverse theo Phase1 train-X scaler đã khóa. Features own-grid seven-variable lags/rolling, lat/lon, known calendar/lead; không cần nhãn tương lai lúc inference. Model không tự tạo được initial atmospheric state vận hành.

## Artifact và import một lệnh

Completed ZIP giữ reports/metrics/figures/models/trials/logs/source snapshot/config/environment/manifest, cùng **factorized raw prediction NPY cubes + origins Parquet + schema**. Định dạng này được chuẩn reporting cho phép; tránh lặp hàng trăm triệu identity columns trong long Parquet. Mỗi giá trị có identity suy ra duy nhất experiment/model/split/origin/valid/lead/target/lat/lon/interval; mọi cohort cell là QC-valid, canonical QC/provenance khóa bằng input manifest. Không phải chỉ lưu metric tổng hợp. Tất cả file, model, reference và prediction có SHA256.

```powershell
python kaggle/weather_ai/phase2/import_kaggle_results.py "C:\Users\user\Downloads\weather_ai_phase2_results.zip" --dry-run
python kaggle/weather_ai/phase2/import_kaggle_results.py "C:\Users\user\Downloads\weather_ai_phase2_results.zip"
```

Import kiểm đầy đủ trước commit: safe ZIP/no links/path traversal/case collisions/size limit, exact manifest file set/SHA256, dataset pin, source compatibility, configs/selection, registry/features, prediction identity/cohort/shape/finiteness, metrics coverage, figure sources, rồi **một fixture inference 7.560 values** từ weights có tolerance unit riêng. Không training/evaluation/bootstrap/render local; không thực thi source/pickle trong ZIP. `--dry-run` không ghi experiment/model đích.

Reports/full evidence vào `reports/weather_ai/phase2/<experiment_id>/`; models sao chép riêng vào `artifacts/weather/research/weather_ai/phase2/<experiment_id>/`, có origin manifest liên kết. Full evidence trong reports giữ nguyên để kiểm manifest; bản model research tiện tái sử dụng. `import_receipt.json` là local receipt bổ sung, không giả là file Kaggle có trong manifest gốc. Không ghi đè ID cũ; lỗi trước commit không công bố import một phần, lỗi rename rollback model tree.

Adapter: `ResearchPredictor(<full-package-root>).predict(...)` yêu cầu đúng 28 states `[28,7,6,3]`, UTC integer hours tăng6h, channel/unit/grid/QC/source đúng contract; trả `[n_leads,7,6,3]`, không training lại. ResearchPredictor(<research-model-directory>) also loads the imported model-only directory directly, using the same locked feature source and saved-weight contract.

## Troubleshooting và trạng thái

### Sửa ngay session v4 bị backend/sitecustomize

Nếu dependency đã cài nhưng import probe lỗi `matplotlib_inline.backend_inline` và `No module named wrapt`, tạo một cell **trước phần 2 — Environment** và chạy:

```python
import os, sys, subprocess
os.environ["MPLBACKEND"] = "Agg"
subprocess.run([
    sys.executable, "-m", "pip", "--python",
    "/kaggle/working/weather_ai_runtime_v4/venv/bin/python",
    "install", "--only-binary=:all:", "wrapt==1.17.3",
], check=True)
```

Sau đó chạy lại cell Environment, rồi các cell phía sau. Giữ nguyên Dataset/notebook **v4** đang khớp hash; đây chỉ là sửa environment, không thay source payload/model params. Không tạo lại dataset hoặc training local. Phiên bản đầy đủ mới **v5** đã khai báo wrapt và ép Agg trong **từng child process** trước import; dùng ZIP v5 cùng notebook v5 cho lần Run All mới, không trộn source hai version. `wrapt` là dependency của startup hook Kaggle, không phải predictor.

Nguồn: [Matplotlib backend environment](https://matplotlib.org/stable/users/explain/figure/backends.html); [Kaggle sitecustomize.py](https://github.com/Kaggle/docker-python/blob/main/patches/sitecustomize.py) import wrapt trực tiếp. V5 còn dừng khi import probe có `Error in sitecustomize` dù process exit0; không ghi runtime_ready trước khi startup sạch.

- Không tìm thấy Dataset: xem Files trong Input, chỉnh duy nhất `INPUT_PATH`; không dùng đường dẫn Windows trong notebook.
- Dependency mismatch/Internet disabled: xem log pip và requirements; không coi notebook chưa chạy là completed.
- Nếu gặp log `Downloading numpy-1.26.4.tar.gz` hoặc `pandas-2.1.4.tar.gz` trên Python3.13: đó là gói v3 cũ không tương thích. **Stop session**, upload ZIP **v4** thành Dataset version mới, import notebook v4 khớp và bắt đầu session mới. Attach đúng version mới, bỏ input cũ trùng tên; giữ `INPUT_PATH=None` nếu chỉ một gói. Không chỉ sửa requirements trong cell hoặc bỏ checksum để dùng hai version lẫn nhau. Experiment ID mới mặc định `phase2_kaggle_v2_20261122`; lần lỗi dependency cũ chưa đến training, giữ log lỗi và không gọi đó là kết quả model.
- Out-of-memory/quota: không giảm target/H âm thầm. Dùng grouped training và checkpoint đã lưu; nếu cần thay compute budget phải protocol/ID mới.
- Checksum/schema/version sai, thiếu ZIP predictions/weights hoặc model library mismatch: importer fail-closed. Tải lại đủ archive, giữ manifest; không sửa số hash để import.
- ZIP có folder bao ngoài: chọn root chứa `experiment_manifest.json` khi import thư mục, hoặc ZIP gốc mà notebook tạo. Không import checkpoint/local partial run.
- Kaggle render/reproduction chưa chạy: figures và forecast metrics **NOT_AVAILABLE**, không đưa ảnh mẫu vào khóa luận. Visual content quality cần review hình thật trên Kaggle; layout bounds check không thay scientific review.

Lifecycle: `PREPARED_FOR_KAGGLE` → `KAGGLE_EXPERIMENT_RUNNING` → `KAGGLE_EXPERIMENT_COMPLETED` → `RESULTS_IMPORTED_AND_VERIFIED` → `RESEARCH_CANDIDATE_READY`. `OPERATIONAL_RELEASE_APPROVED` là gate riêng, scripts không cấp. **GO upload/Run All; NO-GO tuyên bố Phase2 training hoàn tất hoặc đủ operational 15 ngày trước bằng chứng**.

Local attempts trước chỉ đạo Kaggle-first được giữ riêng với marker SUPERSEDED, không đưa vào package, không tiếp tục full evaluation và không dùng thay Kaggle results. Chưa có Kaggle metrics để phân tích improvement; mọi khả năng khoa học vẫn PROPOSED/NOT_AVAILABLE tới khi notebook thực thi.

Ngày báo cáo trong config là ngày protocol theo client (22/11/2026); thời gian thực thi UTC, runtime và từng session trên Kaggle được ghi riêng trong environment/logs. Guard production trên Kaggle rỗng vì gói không có release production; local importer kiểm hash production thực trước/sau import, không coi guard rỗng là kiểm artifact production từ xa.

Nguồn compatibility: [Pandas2.2.3 hỗ trợ Python3.13](https://pandas.pydata.org/pandas-docs/version/2.2/whatsnew/v2.2.3.html), [NumPy2.1 bắt đầu hỗ trợ Python3.13](https://numpy.org/doc/2.1/release/2.1.0-notes.html), [pip --python quản lý venv không có pip](https://pip.pypa.io/en/stable/topics/python-option/). Đây là evidence dependency, không phải bằng chứng notebook đã chạy end-to-end trên Kaggle.
