# Merge and apply

Source: https://inditextech.github.io/kumoss/prerelease/main/guides/merge-and-apply/

Once you have reviewed a session’s results, this guide takes you from the session branch to applied infrastructure: you open the pull request, get it reviewed, merge it, and apply exactly the plan you reviewed. If a **Deployment Blocked** screen opens on the way, see [If the session is locked](#session-locked).

## Prerequisites

- A session with results, reached by following [Follow a session](follow-a-session.md).
- The `developer` role; see [Roles and permissions](../reference/roles-and-permissions.md).

## Steps

1. In the results view, choose **Create PR**. Kumoss writes the title and description and opens the pull request from the session branch on your Git provider. This can take a minute. When it is ready you see "Here is your Pull Request."
2. Choose **View Pull Request** and review it with your team. The button appears when the link points at a recognized Git host; otherwise copy the link from the session details. Your team’s normal review and CI apply. To make changes, type them as a follow-up request: the new round pushes to the same branch and updates the pull request.
3. When the review is done, choose **Approve PR and Apply**, then **Confirm and Apply**. The confirmation asks you to confirm that you read and understood the report and the proposed changes. **Confirm and Apply** merges the pull request into the default branch and starts the apply; to ask for help instead, choose **Request Review**, which sends a support request. The engine executes exactly the plan you reviewed; it is not re-planned. The apply-results screen shows **Succeeded**, **Partially Applied**, or **Failed**, with the execution summary, the resources created, updated, destroyed, or failed, and recommendations.

> **Note**
> In drift-remediation and import sessions the button reads **Approve and Merge PR** and only merges: the merge is the remediation, an import is
> already in the state, and no apply follows. See
> [Comparing the operating modes](../reference/operating-modes.md#compare-modes).

## If the session is locked

If the **Deployment Blocked** screen opens instead of the merge controls, the session is locked: you can still create the pull request, but merge and apply are refused. Expand **Why** to see what locked it.

[![Deployment Blocked screen listing the high-impact reason and two blocking compliance findings](https://inditextech.github.io/kumoss/prerelease/main/_images/deployment-blocked.png)](https://inditextech.github.io/kumoss/prerelease/main/_images/deployment-blocked.png)

Figure 1. The Deployment Blocked screen with **Why** expanded: a high-impact verdict, a `critical_deletion` finding from the compliance policy, and a `scope_exceeded` finding from the intent check

See [Resolve a locked session](resolve-a-locked-session.md) for what each cause means and how to get the session unlocked.

## Verify

- The apply-results screen shows **Succeeded**.
- The pull request shows as merged into the default branch on your Git provider.

The session’s own status is not a reliable check: a failed apply also ends the session normally. A failed apply is not retried and nothing is rolled back; read the error on the apply-results screen and start a new request.

After an apply the reviewed plan is consumed. To change anything else, send a new request; a fresh plan is produced and reviewed before the next apply.

## Next steps

- [Make a request](make-a-request.md) to start a new session for the next change.
- [Resolve a locked session](resolve-a-locked-session.md) if a later round locks the session.
- [Remediate drift](remediate-drift.md) to bring changed infrastructure back in line with its code.
