FROM ghcr.io/paperclipai/paperclip:sha-39ab339c76103f7731d7c6a9e81910985f3516a5@sha256:055b90b70c12420d620551a9fe48e6d39c9935fa41abda7e8c39a52c612c4f6c
WORKDIR /app
COPY --chown=node:node patches/paperclip/antigravity-connection-pool.patch /tmp/neuros-pool.patch
RUN sed -i 's/\r$//' /tmp/neuros-pool.patch && git apply --check /tmp/neuros-pool.patch && git apply /tmp/neuros-pool.patch
RUN node scripts/run-tsc.mjs -p packages/shared/tsconfig.json \
 && node --input-type=module -e 'import { transform } from "esbuild"; import { readFile, writeFile } from "node:fs/promises"; for (const f of ["services/ai-connection-router", "services/native-runtime/native-startup-retry", "routes/agents"]) { const source = await readFile("server/src/" + f + ".ts", "utf8"); const {code} = await transform(source, {loader: "ts", format: "esm", target: "node24"}); await writeFile("server/dist/" + f + ".js", code); }' \
 && node server/scripts/bundle-runtime.mjs
RUN pnpm --filter @paperclipai/ui build
COPY --from=reference-router --chown=node:node / /opt/neuros/router/
COPY --chown=node:node patches/paperclip/circular-routing.patch /tmp/neuros-router.patch
WORKDIR /opt/neuros/router
RUN sed -i 's/\r$//' /tmp/neuros-router.patch src/policy.ts tests/policy.spec.ts && git apply --check /tmp/neuros-router.patch && git apply /tmp/neuros-router.patch \
 && mkdir -p node_modules/@paperclipai \
 && ln -s /app/packages/plugins/sdk node_modules/@paperclipai/plugin-sdk \
 && ln -s /app/node_modules/esbuild node_modules/esbuild \
 && ln -s /app/node_modules/vitest node_modules/vitest \
 && node esbuild.config.mjs \
 && /app/node_modules/.bin/vitest run --config vitest.config.ts --no-color
# Python toolchain for the NeurOs v0.2 SDK. Debian marks system Python as externally
# managed, so install DBOS and test dependencies into a dedicated venv owned by the
# runtime user. Bump these pins deliberately and rebuild the image.
ARG NEUROS_DBOS_VERSION=3.9.0
ARG NEUROS_PYYAML_VERSION=6.0.5
ARG NEUROS_JSONSCHEMA_VERSION=4.26.0
ARG NEUROS_PYTEST_VERSION=9.2.0
RUN apt-get update \
 && apt-get install -y --no-install-recommends python3-pip python3-venv \
 && rm -rf /var/lib/apt/lists/* \
 && python3 -m venv /opt/neuros/venv \
 && /opt/neuros/venv/bin/pip install --no-cache-dir \
      "dbos==${NEUROS_DBOS_VERSION}" \
      "pyyaml==${NEUROS_PYYAML_VERSION}" \
      "jsonschema==${NEUROS_JSONSCHEMA_VERSION}" \
      "pytest==${NEUROS_PYTEST_VERSION}" \
 && chown -R node:node /opt/neuros/venv \
 && /opt/neuros/venv/bin/python -c "import dbos, yaml, jsonschema, pytest"
ENV NEUROS_VENV=/opt/neuros/venv \
    PATH=/opt/neuros/venv/bin:$PATH
WORKDIR /app
