# Hardening

Source: https://inditextech.github.io/kumoss/prerelease/main/guides/production/hardening/

This is the third of four pages that expand [Deploy to production](../deploy-to-production.md): with networking and TLS reproduced, this page covers the constraints the current implementation places on runtime and scaling, then the hardening checklist the platform must apply. The checked-in `docker-compose.yml` applies no `cap_drop`, `read_only`, or resource limits to the iac container, or to any other container. Everything below is a recommendation for your platform, never a description of what the stack ships hardened with.

## Runtime and scaling constraints

These are properties of the current implementation, not tuning options:

**Run one core replica.** Sessions execute as in-process background tasks of the API process; the only concurrency control is a compare-and-set flag on the session row; the SSE endpoint polls the database of the same process. A second replica would not share in-flight work and would leave sessions half-run when a pod is replaced. Size the single pod for your expected parallel sessions (each holds a repository clone and several model calls).

**Run one IaC sidecar per workspace volume.** Jobs and their results are held in memory and serialized per workspace path.

**Restarts interrupt runs.** A session that was running when the core restarted keeps its last status; its in-flight flag is released only by the process that set it. Expect to inspect such sessions in the admin panel after a rolling restart.

**Start-up is strict** and ordered: database, Redis, the object-storage artifacts bucket, the Terraform state bucket (created by default, since `storage.terraform_state_bucket` ships non-blank; skipped only if you blank it explicitly to `""`), Langfuse prompt seeding, then git credentials — the last only logs a warning on failure; every other step exits the process. Readiness should be derived from the API answering `GET /api/v1/auth/config`; the core has no dedicated health route.

**The checked-in compose has no healthchecks and no restart policies** for `core`, its own dependencies, or the sidecars (only `proxy` and the Langfuse services set `restart: on-failure`, and only the Langfuse services have healthchecks: the core waits for `langfuse-web` to be healthy); the core’s own DB connection has no retry, Redis retry is under a second, and Langfuse-seeding retry is about 90 seconds. A core that loses a start-up race exits and **stays down** under Compose. On your platform, give the core: a restart policy, a startup probe with a generous failure threshold (allow for the ~90-second Langfuse wait), and a liveness probe on `GET /api/v1/auth/config` — otherwise a transient dependency race at boot becomes a permanent outage.

**A remote state backend is mandatory, and by default Kumoss provides it.** The workspace is deleted after each run and the pinned workspace
after apply, and the seeded `.gitignore` excludes **.tfstate, so local state would be lost otherwise. `storage.terraform_state_bucket` ships set to `kumoss-terraform-state`, so the core writes a `backend_override.tf` into each workspace pointing at that bucket under a per-project key. Set the key to `""` to make it yours to provide instead: every repository you onboard must then declare its own remote backend and the sidecar must be able to authenticate to it — verify this before the first real session. Either way, *Kumoss never migrates state** between backends — `init` always runs
`-reconfigure`. See [Configure state backends](../configure-state-backends.md).

## Hardening checklist

Items the repository leaves to the platform. Apply them; none is optional for a shared deployment.

- OIDC enabled; `GET /api/v1/auth/config` shows a non-empty issuer.
- Distinct random bearer tokens on every enabled sidecar, sidecars unreachable except from the core.
- IaC container: dropped capabilities, `no-new-privileges`, read-only root filesystem, resource limits, workload identity instead of static cloud keys, egress limited to registries and cloud APIs.
- IaC sidecar implemented to your organization’s requirements, or the bundled reference consciously accepted for production after review.
- The bundled notifications container already runs as the unprivileged `kumoss` user (10001); give your own mapping and authorization services the same treatment. The `proxy` (nginx) image starts as root and drops privileges only for its workers — give it a non-root image or a Kubernetes `runAsNonRoot` treatment if your policy requires it.
- Langfuse UI behind TLS and network isolation (it has its own login; sign-up is off in the bundled stack); rotated admin password and API keys; retention policy for traces.
- TLS everywhere users and browsers connect; managed database and storage endpoints with TLS.
- Artifacts bucket private except for presigned reads; lifecycle rules.
- State bucket private with no public path at all, versioning and soft delete enabled, no lifecycle expiry, access limited to the core (bucket creation) and the IaC sidecar (read/write).
- Git token scoped to the repositories in scope; LLM provider configured under acceptable data-handling terms.
- Seeded prompts reviewed and adapted before the first user session; they encode a generic policy, including the intent rules. No prompt lists forbidden actions: write your prohibitions as rules in the compliance policies, the general one or a provider’s ([Customize prompts](../customize-prompts.md), [Compliance policy](../../reference/compliance-policy.md)). The conventions in the guideline and resource prompts only guide generation: no check audits a plan against them afterwards, so anything that must hold belongs in a policy.
- With `orchestration.enable_compliance_checker` on, the core starts only if the general compliance policy and the policies of the providers that ship a seed evaluate; keep Langfuse reachable and the policies valid. Keep the checker on: the shipped prompts no longer forbid what the policies deny, so with it off nothing stops `null_resource`, provisioners, `data "external"`, internet-open ingress or admin grants in generated code.
