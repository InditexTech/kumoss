# Follow a session

Source: https://inditextech.github.io/kumoss/prerelease/main/guides/follow-a-session/

After you submit a request, Kumoss takes you to the progress screen and, when the round finishes, to the results. This guide shows what each stage means, how to read the results, and how to return to a session.

## Prerequisites

- A session opened by following [Make a request](make-a-request.md).

## Watch the progress

The progress screen shows an assistant animation, a progress bar, and one short status sentence at a time, such as what is being generated or which validation error is being fixed. A round moves through these stages:

| Stage | What Kumoss is doing | Typical duration |
| --- | --- | --- |
| Filtering | Reading and classifying your request. | Seconds |
| Generating | Writing or editing Terraform files and pushing them to the session branch. | Minutes |
| Validating | Running `init`, `validate`, and `plan` in the engine, and feeding any errors back to the generator. A drift check on the touched resources runs here too, which can cycle through Generating and Validating again. | Minutes; longer for large roots |
| Report | Writing the report and, when enabled, running the compliance check. | Minutes |

You can close the tab: the session continues on the server, and you can reopen it later as described in [Return to a session later](#return). To be told when a round ends, turn on browser notifications from the **Configuration** icon in the header.

> **Note**
> The number of generate-and-validate attempts is limited by
> `orchestration.max_validation_iteration`, five in the shipped
> `config.yaml`. See [Configuration](../reference/configuration.md).

## Read the results

The results screen has the chat on the left and three tabs on the right: **Plan**, **Code**, and **Report**. It opens on **Report**.

A reading order that works: the impact level first, then the **Deleted** and **Recreated** filters of the changes table, then the plan for anything you do not expect, and the cost last.

### Report tab

Kumoss’s summary of the plan, in four parts:

- **Execution Summary**: a paragraph describing the change.
- **Potential Impact**: **Low Impact**, **Medium Impact**, or **High Impact**, with a description. Choose the card for the status, the description, and detail bullets. With the default criteria, high means destructive actions, restarts, downtime, or critical networking changes; medium means configuration updates that change behavior without guaranteed downtime; low means isolated new resources or non-disruptive updates such as tags or locks. Depending on your deployment, a high impact locks the session; see [High impact](resolve-a-locked-session.md#high-impact).
- **Estimated Cost**: a monthly figure, and the derived hourly one, for resources with a fixed price. Usage-based and free resources appear in the breakdown as "Usage-based" or "Free" and are left out of the total. Treat the figure as an approximation for comparison, not as a quote.
- **Changes table**: filter by **All**, **Created**, **Updated**, **Deleted**, or **Recreated**. Each row names a resource with a short note; choose it for the description and the raw plan detail.

[![Report tab with the Execution Summary](https://inditextech.github.io/kumoss/prerelease/main/_images/session-report.png)](https://inditextech.github.io/kumoss/prerelease/main/_images/session-report.png)

Figure 1. The Report tab of a generate round that adds a private storage account: a medium impact, an estimated fixed cost of $7.30 a month, three created resources, and one updated subnet

Drift and import rounds produce a different report; see [Read the drift report](remediate-drift.md#drift-report) and [Import infrastructure](import-infrastructure.md).

### Plan tab

The plan text exactly as the engine produced it. This is the authoritative description of what would change: when the report and the plan disagree, the plan is right.

### Code tab

Every file the session has created or modified so far, across rounds, as diffs.

### Compliance findings

When the compliance check runs, its findings are stored as the round’s **Compliance Check** artifact in the session details: a summary, each violation with its severity, rule id, and resource, and the rules that passed. Findings from the compliance policy carry a **policy** badge, findings from the intent check an **intent** badge. When a finding locks the session, the same findings appear under **Why** on the **Deployment Blocked** screen; see [Resolve a locked session](resolve-a-locked-session.md).

## Return to a session later

You can reopen a session from three places:

- **Footer**: on the start screen, the **Sessions** panel lists your most recent sessions with date, request, and project. **View all** opens the full list.
- **User page**: the user icon in the header shows your profile, your **Session History** with **View all sessions**, and, for reviewers, the **Admin Panel**.
- **Your sessions list**: search by project, request text, or session id, and filter by type and status.

Open a row in the sessions list for the session’s details: the timeline of rounds and statuses, the artifacts (report, plan, compliance check, and changed files, viewed inline), the session id, path, providers and their scopes, and the repository and pull request links.

To continue, choose **Reload Session**. It reopens the session in the wizard, where you can create the pull request, apply, or send a follow-up request. Failed sessions cannot be reloaded.

Only you and reviewers with a panel role can see your sessions, and nobody else can act on them.

## If something goes wrong

### The request is declined or answered

You are taken to the results screen, and the filter’s explanation, or the answer to your question, is the last message in the chat. Nothing was changed and nothing was pushed for that round. To continue in the same session, type a new request in "Ask a follow-up question…​"; earlier rounds' results stay visible on the right.

### The session fails

The round is marked failed with a reason. The most common is "runner failed: Validation loop exceeded.": the engine kept rejecting the code after the last attempt. Other reasons name an engine or repository error. A failed session cannot be resumed ("This session failed and can’t be resumed"); start a new one, usually with a more specific request.

### The connection times out

After long inactivity you see "Connection timed out — no response from server". Reload the page and reopen the session from the footer.

### Your login expires

You see "Your session has expired. Please sign in again." Your Kumoss session keeps running on the server; sign in and reopen it.

## Next steps

- [Merge and apply](merge-and-apply.md) once you are ready to act on the results.
- [Resolve a locked session](resolve-a-locked-session.md) if the round locked the session.
- [Make a request](make-a-request.md) to phrase a follow-up request that the filter accepts.
