# Frequently asked questions

Source: https://inditextech.github.io/kumoss/prerelease/main/faq/

Short answers for people using the Kumoss web application. The longer explanations are in the [Make a request](guides/make-a-request.md) guide; mode-by-mode behavior is in [Comparing the operating modes](reference/operating-modes.md#compare-modes). If the answer you need is not here, see [Support requests](additional-information.md#support-requests).

## FAQ

### Access and roles

Why are the drift and import modes grayed out?

They require the `devops` operation role. New users start as `developer`. Ask your administrator to change your role in the admin portal; it takes effect on your next page load.

Can other people see my sessions?

Only reviewers who hold a panel role (viewer, editor, or admin) can read them, including the conversation. Nobody but you can continue, merge, or apply your sessions.

Why does the login page say my session has expired?

Your identity token expired and the application signed you out. Sign in again. Any Kumoss session that was running continues on the server; reopen it from the footer or your user page.

### Requests

Do I have to specify every parameter?

No. Missing parameters never block a creation request. Kumoss applies your organization’s naming conventions, resource defaults, and the placement it finds in the workspace, and it states the assumptions it made in the response.

My request was declined. Why?

The filter explains the reason in the chat. The three causes are: out of scope (not a Terraform-managed change), an ambiguous target (name the resource), or a missing referent (the thing you refer to does not exist in that repository and path).

Can I ask questions instead of requesting changes?

Yes. Inventory, improvement, and impact questions are answered in the chat; the round ends without changes and you can continue with a change request in the same session.

Can I request several changes at once?

You can, but one intent per request produces better results and clearer reports. Use follow-ups for the next step; they run on the same branch.

Why was my repository URL rejected?

Only `https://` URLs are accepted: SSH (`git@host:path`, `ssh://`), `git://`, `http://`, `file://` and local paths are refused, and so are URLs that embed a password or token. Enter the plain HTTPS URL. Azure DevOps users: the portal’s clone URL starts with `https://<org>@dev.azure.com/…​`; that `<org>@` prefix is accepted, but it must match `GIT_USER` (see [Git credentials](guides/production/secrets-and-credentials.md#git-credentials)), so removing it is the safe choice. Only `github.com`, `gitlab.com` (no subgroups), and `dev.azure.com` are supported for pull requests. The repository must also be reachable by Kumoss’s service account; when it is not, the answer is always "Repository is not reachable or access was denied." whatever the cause, and the exact git error is only in the core log.

Why does Kumoss say it found no root module paths?

It only sees files committed on the repository’s default branch, and it offers a directory only when it contains `.tf` files and no part of its path is `modules`, `examples`, `example`, or `.terraform`. Commit the Terraform files to the default branch, or move them out of an excluded directory. The rules are in [Repository layout](reference/repository-layout.md#terraform-roots).

Why is my directory not offered as a root module path?

Either it sits under an excluded directory name, or it is nested under another directory that already qualifies as a root (for example `platform/network/` under a `platform/` that has a `main.tf`); in that case pick the parent, Kumoss works from there.

Why am I not asked which cloud provider to use?

Kumoss reads the providers from the root module’s `required_providers`, so a module that uses several (say `azurerm` and `kubernetes`) gets all of them in one session. It asks only what the code cannot tell: the subscription, project, account or compartment of each `azurerm`, `google`, `aws` or `oci` provider, and values for required variables, once per root module. The answers are kept in a `kumoss.yaml` file next to the module. See [Root module manifest](reference/root-module-manifest.md).

Why does Kumoss ask for the module’s inputs again?

The inputs form only appears when the module needs something its `kumoss.yaml` does not cover. Either the pull request that committed `kumoss.yaml` has not been merged yet (Kumoss reads the default branch), or the module changed: a new required variable, a new cloud provider, a deleted var file you had picked, or a secret whose stored value is gone. Only what is missing is asked.

### Sessions

How long does a session take?

From a couple of minutes for a small change to considerably longer for large roots: generation and up to five validation attempts run first, then a drift check and the report. The progress screen shows what is happening at each moment.

Can I close the browser?

Yes. The session runs on the server. Reopen it from the **Sessions** panel in the footer or from **View all sessions** on your user page.

Why can I not continue a failed session?

A failed round ends the session for good. Start a new session; if the failure was "Validation loop exceeded.", make the request more specific or split it.

Why does nothing happen when I send a second request while one is running?

Only one operation runs per session at a time. Wait for the current round to finish; the input is disabled during a run.

What is the branch called?

`Kumoss/YYYY-MM-DD_HHMMSS` in UTC, created on the first request of the session. Every round pushes to it.

### Results

What do Low, Medium, and High impact mean?

With the default criteria: high is destructive actions, restarts, downtime, or critical networking changes; medium is a significant configuration update that changes behavior without guaranteed downtime; low is isolated new resources or non-disruptive updates such as tags.

Is the estimated cost accurate?

It is an approximation of fixed monthly prices for the resources in the plan, taken from public pricing pages when the report was written. Usage-based and free resources are listed but not included in the total. Use it to compare options, not as a quote.

Where are the compliance findings?

In the session details, as the round’s **Compliance Check** artifact: a summary, each violation with its severity, rule id, and resource, and the rules that passed. When a finding locks the session, the same findings appear under **Why** on the **Deployment Blocked** screen. Findings from the compliance policy carry a **policy** badge, and findings from the intent check an **intent** badge. See [Compliance findings](guides/follow-a-session.md#compliance-findings).

Can I download the plan or the report?

Not as files. The plan, report, and changed files are shown inline in the results view and in the session details; the code itself is on the session branch in your repository.

### Locks and approvals

Why is my session locked?

The compliance check found an error-level or critical violation (with the default rules: from the intent check, changes outside the scope of your request or parts of the request left undone; from the compliance policy, a standalone deletion, a removed customer-managed encryption key, a `null_resource`, provisioner or `data "external"`, or one of the provider policies' prohibitions such as a port open to the internet), a compliance policy could not be evaluated, or the impact was rated High in a deployment that locks on high impact. See [Why a session is locked](guides/resolve-a-locked-session.md#why).

What can I do while locked?

Read everything, continue the conversation, and create the pull request so reviewers can see the diff. Merging and applying are refused.

How is a lock released?

A reviewer with the editor or admin panel role unlocks the session from the admin panel, or a new request in the same session produces a result that passes cleanly. A reviewer’s unlock lasts until your next generate round. See [Unlock the session](guides/resolve-a-locked-session.md#unlock).

Why is a deletion I explicitly asked for flagged?

The compliance policy denies any standalone deletion as a critical violation regardless of the request; only a recreate of the same resource is allowed. The check is deterministic, so rephrasing does not help. A reviewer can unlock the session after looking at it, and your organization can adapt the policy; see [Write a policy rule](guides/write-a-policy-rule.md).

### Pull requests and apply

Do I have to open a pull request?

The API allows a direct apply, but the web application does not offer a standalone Apply button. You reach apply through **Approve PR and Apply**, which merges the pull request and then applies, so in the web application the pull request is the route to apply — which is also the recommended one, because it brings your team’s review and CI into the decision.

Reviewers asked for changes. What now?

Type the changes as a follow-up request in the same session. The new round pushes to the same branch, so the pull request updates.

What exactly does Approve PR and Apply do?

After you confirm, it merges the pull request into the default branch and executes the plan you reviewed, without re-planning. The apply-results screen shows what happened.

The apply failed. Will Kumoss retry?

No. The session still closes as completed, with an apply report whose status is the model’s reading of the engine output (normally **Failed**) and a failure notification to your reviewers, which is the signal keyed to the exit code; nothing is rolled back and nothing is re-run. Read the error in the apply results, fix the cause (often cloud permissions or a resource that changed since the plan), and send a new request, which produces a fresh plan to review.

Do the import modes import my existing resources?

Yes, in the Azure subscriptions, GCP projects and AWS accounts the root module’s `azurerm`, `google` and `aws` providers point at. OCI, Kubernetes and VMware vSphere scopes cannot be listed, so an import round on a module that uses only those finds nothing to import. Partial Import and Full Import find the resources in your scopes that Terraform does not manage, write resource blocks for them, and run `terraform import` during the round, so they are in the state before the pull request is reviewed. Rejected imports are fed back to the generator and retried. Merging the pull request ends the session; nothing is applied. See [Import infrastructure](guides/import-infrastructure.md).

Where does Terraform state live?

Not in the repository, and not in the working copy Kumoss creates. Out of the box, Kumoss keeps state for you, in a bucket dedicated to state with one state file per project (repository + root-module path), and ignores any `backend` block your repository declares. Your platform team can instead configure Kumoss to leave it in the remote backend your repository’s own Terraform files declare, exactly as it would if you ran the engine yourself. Either way your pull request contains only your infrastructure code — no state file and no backend file — and there is nothing for you to set per session; the details are in [Configure state backends](guides/configure-state-backends.md).

My plan wants to create resources that already exist. Why?

The session is planning against empty state. The most common cause is that your repository keeps its state in its own backend while Kumoss manages state, which is the default: Kumoss then ignores that backend. Other causes are that your platform team turned off Kumoss-managed state and your repository declares no remote backend of its own, that the project’s identity changed — the root-module path moved or the repository was renamed — that your platform team changed the state backend, which Kumoss never migrates, or that Kumoss was upgraded from a release whose state keys also included the cloud scope and the state was not moved (see [Upgrade notes](guides/upgrade-notes.md)). Report it with the session id; an operator can check the state location.

### Data and privacy

What data leaves Kumoss when I make a request?

Your request text, the conversation, the repository files the agent reads, the plan, and validation errors are sent to the language model your platform team configured and stored in the tracing system for review. Do not paste secrets into requests or commit them to the repository.

Which cloud credentials does Kumoss use?

The identity your platform team configured for the execution engine, never yours. Your deployment can also plug in an external authorization service that is asked, at the start of each session, whether you may work on that cloud, repository, and root module path; in the shipped configuration that service is switched off and no such check runs.

### Getting help

How do I contact support?

Use the chat-bubble **Support** icon in the header, or **Contact Team** on a locked session. The message carries your e-mail, the session id, and the session context automatically and reaches the reviewers of your deployment.

Support says notifications are disabled.

Your deployment has not connected a notification channel. Use your organization’s usual support route and quote the session id from the session details.

What should I include when reporting a problem?

The session id, the mode, the repository and path, what you asked, and what you expected instead. Reviewers can then open the session’s history, artifacts, and traces.

See [Support requests](additional-information.md#support-requests) for the full detail on what each support channel carries and how it is routed.
