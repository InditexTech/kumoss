# Remediate drift

Source: https://inditextech.github.io/kumoss/prerelease/main/guides/remediate-drift/

The Kumoss web application offers two drift modes: Partial Drift Remediation, for a specific set of resources you describe, and Full Drift Remediation, for the whole configuration in the root module path. They share the same prerequisites and workflow shape, and differ only in how targets are selected. This guide covers both.

## Prerequisites

- The `devops` operation role, assigned per user and checked by the API on every request. `devops` is above `developer`. See [Roles and permissions](../reference/roles-and-permissions.md) for the complete role matrix.
- A repository URL and, the first time, the root module’s scopes and variable values, as covered in [Make a request](make-a-request.md). In the web application, both drift modes are shown disabled below `devops`, with the hint "Requires the devops operation role."

## Partial drift remediation

**Use case.** Someone changed resources outside Terraform (a console edit, a hotfix) and you want the code and state reconciled for a specific set of resources: "resolve the drift on the web security group".

**Required inputs.** Repository URL and a **non-empty** request describing which resources to reconcile. The API rejects a partial drift request with an empty text.

**Workflow.**

1. **Filtering.** The request filter runs in drift mode: it accepts requests to resolve or scope drift and declines requests to create or modify infrastructure as an operation mismatch.
2. **Prompt composition**, as in generate.
3. **Target selection.** The target generator, in drift mode, derives Terraform targets from the request, the history, the selected resource prompts, and the `general/guidelines/targeting_policies` prompt.
4. **Detect and remediate loop**, up to `orchestration.max_drift_reports` iterations (3 by default). The first iteration runs `init`, `validate` and `plan -out` on the targets; each later one reads the plan its predecessor’s last remediation cycle validated, and only plans for itself if that cycle produced nothing. Every iteration then runs `show -json` on the plan artifact, derives the drift from it, stores the drift report as an artifact (or the plan output, when the targets are already in sync), splits the drift into operations, drops the operations covered by the `<provider>/guidelines/drift_exceptions` rules of the module’s providers, groups the survivors in batches of `orchestration.drift_group_operations` (8), and runs a generate and validate cycle per group. When every operation is excluded the loop stops there: re-planning would only rediscover the same drift. `init` is submitted once per round — the initialized flag lives on the engine client built for that background run — and is re-run automatically when the engine’s output asks for `terraform init`, for example after a remediation cycle adds a provider or module block.
5. **Report.** A `drift` JSON report with a summary, an outcome (`Succeeded`, `Partial`, `Failed`) and the remediated resources, plus two blocks that appear only when they apply: `unreconciled_drift` for drift the round could not fix and `whitelisted_exceptions` for drift left alone on purpose under the exception rules. The report generator derives the remediated resources from the branch’s own changes — it must call `diff_history` before reporting anything, and the diff is the only source it may name a remediated resource from. The two leftover blocks come from the round instead, not from the diff. Whitelisted exceptions do not lower the outcome: leaving them alone is the intended result, so a round that reconciled everything else still reports `Succeeded`.

**Inspects existing IaC and state.** Yes; drift is computed from the plan against real state.

**Targets.** Selected by the target generator from your description.

**Artifacts and reports.** Drift reports and plans per iteration, code-change files, a `drift` JSON report, a pushed branch.

**Plan pinned.** **No.** Drift sessions do not pin a plan, so apply on a drift-only session is accepted with `202`, and then the background round fails with `No reviewed plan is pinned for this session; run a generate or drift round before applying.` Take the "or drift" in that message with a pinch of salt — only a generate round pins a plan, so a drift round does not clear the error. That marks the **session** `FAILED`, not just the round, so it can no longer be continued, applied, or reused — only a new session will do.

**Apply, pull requests, compliance, locks.** You can create a pull request from the branch. Drift rounds run no compliance check and never set the lock. Apply is unavailable until a generate round pins a plan. In the web application a drift session therefore ends at the pull-request merge: the merge button is labeled for merging only, and no apply is triggered afterwards.

**Example.** "Resolve the drift on security group `sg-web-demo`; someone opened port 8080 in the console." Kumoss plans with `-target` on that security group, detects the extra ingress rule, and generates code that restores the declared rules. You review the drift report and open a pull request.

**Limitations.**

- No compliance check, no impact banner, no lock, no pinned plan.
- Remediation is bounded by the iteration and group limits; leftover drift is reported in the report’s `unreconciled_drift` block and pulls the outcome down to `Partial`.
- Drift covered by the providers' `drift_exceptions` rules is never remediated; it is reported separately in `whitelisted_exceptions`, with the rule that covers it, and does not lower the outcome.

## Full drift remediation

**Use case.** Reconcile the whole configuration in the root module path, for example after a period of manual changes.

**Required inputs.** Repository URL and request text. The text is required by the API, is recorded as the round’s request and is given to the prompt compositor, but no filter runs on it and no targets are derived from it.

**Workflow.** Identical to [partial drift remediation](#partial-drift-remediation) except that the request filter and the target generator are skipped: the plan runs with **no targets**, covering every resource in the configuration, and the same detect and remediate loop and `drift` report follow.

**Inspects existing IaC and state.** Yes, the entire configuration.

**Targets.** None; whole workspace.

**Artifacts, plan pinning, apply, compliance, locks.** As for partial drift: artifacts and a `drift` report, no pinned plan, no compliance check, no lock, apply unavailable until a generate round pins a plan, and the web application ends the session at the pull-request merge.

**Example.** "Reconcile everything in `envs/dev`." Kumoss plans the whole root, finds two drifted resources, generates the reconciling changes, and reports `Succeeded`.

**Limitations.**

- Large roots take longer and consume more model calls; the first detection pass plans the whole configuration, and so does every remediation cycle.
- Drift covered by the providers' `drift_exceptions` rules is never remediated; it is reported separately in the report’s `whitelisted_exceptions` block, with the rule that covers it, and does not lower the outcome.
- The report is written from the whole branch diff, so a session that runs several drift rounds sees each report attribute every change on the branch, including the ones an earlier round made.

## Read the drift report

A drift round’s **Report** tab shows a **Drift Summary**, an outcome (**Succeeded**, **Partial**, or **Failed**), and these sections:

- **Remediated Resources**: each resource Kumoss reconciled, with the file, the change, and the reason.
- **Drift Not Reconciled**: drift Kumoss could **not** fix, because the remediation ran out of iterations or the drift could not be read. Each entry gives the reason and what still differs. This is what makes an outcome **Partial**; act on it.
- **Left Alone by Exception Rules**: drift Kumoss deliberately did not touch, because one of your platform’s drift exception rules covers it. Each entry names the change and quotes the rule. This is the intended behavior and does not lower the outcome, so a report can say **Succeeded** and still list entries here.

The last two sections appear only when the round left drift behind. For the rest of the results screen, see [Read the results](follow-a-session.md#results).

## Next steps

- [Merge and apply](merge-and-apply.md) to open and merge the pull request; a drift session ends there.
