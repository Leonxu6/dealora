# Dealora on the official Hermes Agent image, the version this release is tested with.
# Build and run it with docker compose from the repository root (see docs/deployment.md):
#
#   cp .env.example .env            # then fill in DEEPSEEK_API_KEY and DEALORA_PASSWORD
#   docker compose run --rm setup   # tell her about your company (once)
#   docker compose up -d            # she works; the workbench is on http://localhost:9120
ARG HERMES_IMAGE=nousresearch/hermes-agent:0.23.5

# The workbench bundle of the release, when there is one for this version (the gateway serves it).
FROM alpine:3.20 AS workbench
ARG DEALORA_VERSION=v0.1.0
RUN mkdir -p /dist && (wget -qO- "https://github.com/Leonxu6/dealora/releases/download/${DEALORA_VERSION}/dealora-workbench-${DEALORA_VERSION}.tar.gz" \
      | tar -xz -C /dist || echo "no workbench bundle for ${DEALORA_VERSION}; build it with workbench/scripts/build.sh")

FROM ${HERMES_IMAGE}
COPY --chown=10000:10000 . /opt/dealora
COPY --from=workbench --chown=10000:10000 /dist /opt/dealora/workbench/dist
# HERMES_HOME is /opt/data, the image's data volume: her profile, records and notes live there.
ENV DEALORA_HERMES_HOME=/opt/data \
    HERMES_WEBAPP_DIST=/opt/dealora/workbench/dist
