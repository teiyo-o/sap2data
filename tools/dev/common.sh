# Shared by the development scripts. Run against the checkout, even with an older image.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
S="$PWD/tests/output"
mkdir -p "$S"
dev_python() {
  docker run --rm --network none --cpus "${SAP_TEST_CPUS:-1}" --memory 2g \
    --user "$(id -u):$(id -g)" --tmpfs /tmp -e PYTHONPATH=/app/src \
    -v "$PWD:/app:ro" -v "$S:/app/tests/output" --entrypoint python sap2data "$@"
}
