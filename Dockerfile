# Compiles llama.cpp for any x86-64 or ARM computer. The compiler stays out of the final image.
FROM python:3.12-slim AS llama
RUN apt-get update && apt-get install -y --no-install-recommends build-essential cmake ninja-build
# REPACK would keep a second copy of the model in memory
ENV CMAKE_ARGS="-DGGML_NATIVE=OFF -DGGML_CPU_REPACK=OFF -DLLAVA_BUILD=OFF -DMTMD_BUILD=OFF"
# One compiler for every 2 GB of free memory, and never more than 4. Without a limit there is one per processor, which can fill the memory and end the desktop session
RUN jobs=$(awk '/^MemAvailable/ { n = int($2 / 2097152); if (n > 4) n = 4; if (n < 1) n = 1; print n }' /proc/meminfo) && echo "Compiling with $jobs jobs" \
 && CMAKE_BUILD_PARALLEL_LEVEL=$jobs pip wheel --no-cache-dir --no-deps -w /wheels "llama-cpp-python==0.3.38"

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_ROOT_USER_ACTION=ignore MALLOC_ARENA_MAX=2 MALLOC_MMAP_THRESHOLD_=1000000
# The MALLOC settings give freed memory back at once, which makes the peak lower and always the same
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/*
COPY --from=llama /wheels /wheels
COPY requirements.txt requirements-test.txt ./
# The OCR package asks for the desktop build of OpenCV. The headless one is the same without the screen libraries.
RUN pip install /wheels/*.whl -r requirements.txt -r requirements-test.txt "setuptools>=77.0.3" \
 && pip uninstall -y opencv-python && pip install opencv-python-headless && rm -rf /wheels
COPY . .
RUN pip install --no-build-isolation --no-deps .
USER 1000:1000
ENTRYPOINT ["sap-parse"]
CMD ["--help"]
