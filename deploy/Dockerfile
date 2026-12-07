# Dealora on the official Hermes Agent image, the version this release is tested with.
# Build and run it with docker compose from the repository root (see docs/deployment.md):
#
#   cp .env.example .env              # then fill in DEEPSEEK_API_KEY and DEALORA_PASSWORD
#   docker compose run --rm setup     # tell her about your company (once)
#   docker compose up -d dealora      # she works; the workbench is on http://localhost:9120
ARG HERMES_IMAGE=nousresearch/hermes-agent:v0.23.5

# The workbench: the bundle in workbench/dist when this checkout has one (CI puts the one it built
# there), else the release's prebuilt bundle.
FROM alpine:3.20 AS workbench
ARG DEALORA_VERSION=v0.1.0
COPY workbench/ /src/
RUN if [ -f /src/dist/index.html ]; then cp -R /src/dist /dist; else \
      mkdir -p /dist && (wget -qO- "https://github.com/Leonxu6/dealora/releases/download/${DEALORA_VERSION}/dealora-workbench-${DEALORA_VERSION}.tar.gz" \
        | tar -xz -C /dist || echo "no workbench bundle for ${DEALORA_VERSION}: run workbench/scripts/get.sh before building"); \
    fi

FROM ${HERMES_IMAGE}
COPY --chown=10000:10000 . /opt/dealora
COPY --from=workbench --chown=10000:10000 /dist /opt/dealora/workbench/dist
# HERMES_HOME is /opt/data, the image's data volume: her profile, records and notes live there.
# DEALORA_DOCKER: the dealora command names the docker compose steps instead of its own start.
ENV DEALORA_HERMES_HOME=/opt/data \
    HERMES_WEBAPP_DIST=/opt/dealora/workbench/dist \
    DEALORA_DOCKER=1
