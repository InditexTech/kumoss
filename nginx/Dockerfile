# The bundle is architecture-independent, so build it natively instead of
# under emulation when publishing multi-arch images.
FROM --platform=$BUILDPLATFORM node:26-alpine@sha256:6bd9ab43c0ec0190ca7b2d193906cb8b7edf6e7f4afa43ddeccd6452710bffb5 AS builder

COPY ./client/web /public

WORKDIR /public

# Header documentation button (client/web/src/constants/documentation.ts).
# Vite inlines these into the bundle, so they are build-time only. Leave
# them unset for the official docs and built-in icon; an empty
# VITE_DOCUMENTATION_URL hides the button.
ARG VITE_DOCUMENTATION_URL
ARG VITE_DOCUMENTATION_ICON_URL

RUN  npm ci && npm run build

# Keep the tag next to the digest so the nginx version is visible in reviews
# and scans (the digest alone is what Docker resolves). 1.31.9 fixes the
# HTTP/2 CVE-2026-123007 "nginx2root" (affects 1.9.5-1.31.8).
FROM nginx:1.31.10@sha256:a786635fd3c7b9a57ea089ab1c0713e510f3b548b65fe699ce3d59e4a926b37e

RUN rm /etc/nginx/conf.d/default.conf

COPY nginx/nginx.conf /etc/nginx/conf.d/default.conf

COPY --from=builder /public/dist /public/dist

COPY ./client/web/favicon /public/favicon

