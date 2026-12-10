# SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
#
# SPDX-License-Identifier: Apache-2.0

# IaC engine: OpenTofu, taken from the official minimal image (the
# install method the OpenTofu project documents for custom images).
FROM ghcr.io/opentofu/opentofu:1.13.11-minimal@sha256:e7cb7de7e0da44750e7023987ce7a9792c32965a538d21427dce33015fdb607e AS tofu

FROM ghcr.io/astral-sh/uv:0.13.13@sha256:b22461f453ec935bce4a4c3f81f6a0b108868936a28d19ba268187a561bb27af AS uv

FROM python:3.15-slim@sha256:65a65fc7b30b06cb6df4930fd4650697cb23f4c2698ab81fc87e4b031bc36928 AS base

# Unprivileged runtime identity. The uid/gid MUST match the core image's
# (same ARG names and defaults in core/Dockerfile): both containers
# share the `workspaces` volume read-write.
ARG KUMOSS_UID=10001
ARG KUMOSS_GID=10001
RUN groupadd --gid "${KUMOSS_GID}" kumoss \
    && useradd --uid "${KUMOSS_UID}" --gid "${KUMOSS_GID}" \
        --create-home --home-dir /home/kumoss --shell /usr/sbin/nologin kumoss \
    && mkdir -p /workspaces && chown kumoss:kumoss /workspaces

WORKDIR /app

COPY --from=uv /uv /uvx /bin/

# Terraform CLI installation. TARGETARCH is set by BuildKit (amd64, arm64),
# which matches HashiCorp's release naming.
ARG TERRAFORM_VERSION=1.16.0
ARG TARGETARCH
COPY --from=tofu /usr/local/bin/tofu /usr/local/bin/tofu
RUN tf_zip="terraform_${TERRAFORM_VERSION}_linux_${TARGETARCH}.zip" \
    && apt-get update \
    && apt-get install -y --no-install-recommends curl unzip ca-certificates \
    && curl -fsSL "https://releases.hashicorp.com/terraform/${TERRAFORM_VERSION}/${tf_zip}" -o "/tmp/${tf_zip}" \
    && curl -fsSL "https://releases.hashicorp.com/terraform/${TERRAFORM_VERSION}/terraform_${TERRAFORM_VERSION}_SHA256SUMS" -o /tmp/terraform_SHA256SUMS \
    && (cd /tmp && grep " ${tf_zip}\$" terraform_SHA256SUMS | sha256sum -c -) \
    && unzip -q "/tmp/${tf_zip}" -d /usr/local/bin \
    && rm "/tmp/${tf_zip}" /tmp/terraform_SHA256SUMS \
    && apt-get purge -y unzip \
    && rm -rf /var/lib/apt/lists/*

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_HTTP_TIMEOUT=120 \
    UV_CONCURRENT_DOWNLOADS=4 \
    PATH="/app/.venv/bin:$PATH" \
    HOME=/home/kumoss

COPY services/iac/pyproject.toml services/iac/uv.lock ./

RUN uv sync --locked --no-default-groups

COPY --chown=kumoss:kumoss services/iac/src ./src

USER ${KUMOSS_UID}:${KUMOSS_GID}

EXPOSE 8082

CMD ["uvicorn", "src.main:app", "--host", "0.0.0.0", "--port", "8082", "--timeout-keep-alive", "75"]
