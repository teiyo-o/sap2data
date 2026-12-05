# Development scripts

Build the image once with `docker build -t sap2data .`. Run scripts directly from the checkout. They mount the current code read-only and write results to `tests/output/`. Each container runs offline with one CPU and 2 GB of memory by default.

- `tools/dev/test.sh tests/test_check_page.py` runs the review tests. Omit the path for the entire suite, or use `nomem` to skip memory tests.
- `tools/dev/pt.sh "WORDS"` selects synthetic tests by keyword.
- `tools/dev/hard.sh demo --first 1 --count 10 --mix 4` generates a set. Run `tools/dev/run.sh demo` to score it and `tools/dev/fails.sh demo` to inspect failures.
- `tools/dev/oddrun.sh` generates 24 bills with unfamiliar labels and compares results with and without the model.
- `tools/dev/real.sh` evaluates private PDFs from `tests/pdfs/`. `tools/dev/realcmp.sh` compares both model settings.

For large batches, `tools/dev/score.sh demo "" 4` explicitly starts four workers. Set `SAP_TEST_CPUS` to change the CPU limit per worker.
