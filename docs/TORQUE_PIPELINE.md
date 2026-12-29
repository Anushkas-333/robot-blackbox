# Rebuild the torque experiments

For the bundled tests, follow the [quick start](../README.md#run-the-checks). The steps below rebuild the original dataset-dependent experiments. Use a separate working copy if you want to preserve existing model outputs.

Use Python 3.12, uv and a C++17 compiler. On Windows the host build expects GCC from MSYS2 UCRT64 on PATH or at the standard installation location. The TensorFlow 2.20 environment is isolated from the scikit-learn project.

Download the three joint-1 CSVs from the [prepared KUKA dataset](https://zenodo.org/records/6461868) into data/. Place the first collision and contact tar.zst archives in data/raw_data/. Original archives and generated binary data are ignored by Git.

Use PowerShell in the project folder.

```powershell
uv sync
uv run python train_model.py
uv run --no-project --python 3.12 --with-requirements requirements-inference.txt python quantize_model.py
uv run --no-project --python 3.12 --with-requirements requirements-inference.txt python benchmark_models.py
uv run python export_clips.py
uv run python prepare_raw_data.py
uv run python validate_raw_trials.py
uv run --no-project --python 3.12 --with-requirements requirements-inference.txt python validate_quantized_trials.py
uv run python run_host_validation.py
uv run --no-project --python 3.12 --with-requirements requirements-inference.txt python run_live_validation.py
uv run python summarize_results.py
```

Optional preliminary checks include feature_reference.py followed by feature_check.cpp, memory_sweep.py, compare_memory.py and fault_test.py. Build the C++ checks with the UCRT64 bin directory on PATH.

The board fixtures also use the CNN reference files from `cnn_experiment.py`. Run it in the TensorFlow environment after producing the trial folds. See [data sources](../README.md#data-and-scope) and the [hardware guide](BOARD_BRINGUP.md) before replaying a trial on USB.
