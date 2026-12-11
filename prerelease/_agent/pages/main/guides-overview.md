# Guides

Source: https://inditextech.github.io/kumoss/prerelease/main/guides-overview/

These guides show how to accomplish specific tasks with Kumoss. Pick the group that matches your role, then the guide that states your goal. To watch the main guides play out in one real session, see [See Kumoss in action](see-it-in-action.md).

## Use Kumoss

For developers who ask Kumoss for infrastructure changes.

[Make a request](guides/make-a-request.md)

Open a session and phrase a request the filter accepts.

[Follow a session](guides/follow-a-session.md)

Track progress and read the report, plan, and code.

[Merge and apply](guides/merge-and-apply.md)

Open, merge, and apply the pull request of a session.

[Resolve a locked session](guides/resolve-a-locked-session.md)

Find out why a session is locked and get it unlocked.

## Operating modes

What each kind of session does, from the request to the merge. For the three side by side, see [Operating modes](reference/operating-modes.md).

[Generate infrastructure](guides/generate-infrastructure.md)

Turn a request into validated Terraform code, reviewed as a plan and report before you apply it.

[Remediate drift](guides/remediate-drift.md)

Detect and reconcile drift for a set of resources or a whole Terraform root.

[Import infrastructure](guides/import-infrastructure.md)

Bring existing, unmanaged cloud resources under Terraform management, for a specific set of resources or across a whole scope.

## Review and administer

For reviewers and administrators with a panel role.

[Administer users and locks](guides/administer-users-and-locks.md)

Review any user’s sessions, and manage session locks and roles from the admin panel.

## Customize

For platform and security teams adapting Kumoss to their standards.

[Customize prompts](guides/customize-prompts.md)

Adapt Kumoss to your organization’s standards by editing its prompts in Langfuse.

[Write a policy rule](guides/write-a-policy-rule.md)

Add a deterministic rule to a compliance policy, test it, and publish it.

## Deploy and operate

For operators who install and run Kumoss.

[Deploy to production](guides/deploy-to-production.md)

Plan a production deployment, then work through [secrets and credentials](guides/production/secrets-and-credentials.md), [networking and TLS](guides/production/networking-and-tls.md), [hardening](guides/production/hardening.md), and [operations](guides/production/operations.md).

[Deploy with Helm](guides/deploy-with-helm.md)

Install Kumoss on Kubernetes with the bundled chart, try it on a local kind cluster, and bind cloud credentials through workload identity.

[Enable authentication](guides/enable-authentication.md)

Connect an OIDC identity provider and grant the first administrator access.

[Configure state backends](guides/configure-state-backends.md)

Choose who owns Terraform and OpenTofu state: [the repository](guides/state-backends/repository-declared.md), [Kumoss](guides/state-backends/kumoss-managed.md), or [the deployment](guides/state-backends/sidecar-supplied.md).

[Monitor with Langfuse](guides/monitor-with-langfuse.md)

Read Kumoss’s traces in Langfuse, and know what a trace contains and omits.

Before upgrading an existing deployment, read [Upgrade notes](guides/upgrade-notes.md).

## Develop

For contributors to Kumoss itself.

[Development](guides/development.md)

Run the stack for development, test, type-check, lint, and regenerate the sidecar clients.
