# Build through scripts/check_container_parity.py: minimal staged context only.
ARG PYTHON_IMAGE=python:3.12.13-slim
FROM ${PYTHON_IMAGE} AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 LOCALAPPDATA=/tmp/localapp HOME=/tmp
COPY requirements.lock /build/requirements.lock
RUN python -m pip install --no-cache-dir --require-hashes -r /build/requirements.lock
COPY wheels/reqsim-*.whl /build/
RUN python -m pip install --no-cache-dir --no-deps /build/reqsim-*.whl     && python -c "import importlib.util; assert importlib.util.find_spec('reqsim_eval') is None"
COPY check_container_parity.py /opt/check_container_parity.py
COPY inputs/ /inputs/
WORKDIR /tmp
USER 10001:10001
ENTRYPOINT ["python", "-I", "/opt/check_container_parity.py", "--worker", "--inputs", "/inputs"]
CMD ["--runtime-only"]

FROM runtime AS evaluator
USER 0:0
COPY wheels/reqsim_eval-*.whl /build/
RUN python -m pip install --no-cache-dir --no-deps /build/reqsim_eval-*.whl
USER 10001:10001
CMD ["--evaluator"]
