# See Kumoss in action

Source: https://inditextech.github.io/kumoss/prerelease/main/see-it-in-action/

This page shows Kumoss working on a real cloud environment, from a developer’s first request to an applied change, and then a destructive request that Kumoss holds for review. Watch the four-minute video, then use the walkthrough below to jump to the guide behind each moment.

Your browser does not support the video tag.

## About this recording

- **One unscripted session.** The run was recorded against a real cloud subscription with the default Kumoss stack. Waiting times are shortened; the generated code, plans, reports, and applied results are not edited.
- **Captions and step cards are added in editing.** They explain what happens on screen while the agent works.
- **Sensitive data is blurred.** Subscription identifiers, accounts, and user names are masked. The request was typed in Spanish and is shown in English; Kumoss accepts requests in the language your team uses.
- **The notification cards are a recreation.** They follow the messages Kumoss sends when it locks a session; in the recording, those messages went to a chat channel off screen.

## What you see

| Time | Moment | Learn more |
| --- | --- | --- |
| 0:04 | **The starting point.** An existing cloud environment with an app runtime, secrets, storage, and networking, all managed as code in a repository. | [About Kumoss](about.md) |
| 0:10 | **The request.** A developer writes *My app needs to store images and use a fixed outbound IP* and picks the repository. No tickets, no infrastructure code. | [Make a request](guides/make-a-request.md) |
| 0:23 | **Context first.** Kumoss reads the repository, the infrastructure deployed in the cloud, and the organization’s guidelines for that cloud. | [Generate infrastructure](guides/generate-infrastructure.md) |
| 0:38 | **Standards built in.** The generated code follows the organization’s conventions: private networking, secrets in a vault, least-privilege roles, and deletion locks. | [Customize prompts](guides/customize-prompts.md) |
| 0:54 | **Drift fixed on the way.** Kumoss finds network rules that were changed outside the code and updates the code to match, in the same pull request. | [Remediate drift](guides/remediate-drift.md) |
| 1:10 | **A plan that passes.** Kumoss runs a real OpenTofu or Terraform plan, feeds any errors back to the agent, and checks the result for compliance. | [Generate infrastructure](guides/generate-infrastructure.md) |
| 1:25 | **A report anyone can read.** The summary, the impact, and the estimated monthly cost, followed by the explanation of the drift fix and the generated code. | [Follow a session](guides/follow-a-session.md) |
| 2:00 | **Pull request and apply.** The developer opens the pull request, approves it, and confirms the apply. Kumoss applies exactly the plan that was reviewed. | [Merge and apply](guides/merge-and-apply.md) |
| 2:15 | **Live in the cloud.** The new resources appear in the cloud console, and every agent step is recorded as a trace. | [Monitor with Langfuse](guides/monitor-with-langfuse.md) |
| 2:34 | **Rules defined once.** The platform team keeps its security and architecture rules as versioned prompts that apply to every request. | [Customize prompts](guides/customize-prompts.md) |
| 2:46 | **A destructive request.** The same developer asks to delete the storage account. Kumoss flags the change as high impact. | [Generate infrastructure](guides/generate-infrastructure.md) |
| 3:08 | **Deployment blocked.** The deletion breaks policy, so the session is locked and apply is refused, whoever asks. The platform team is notified. | [Resolve a locked session](guides/resolve-a-locked-session.md) |
| 3:27 | **Humans approve.** An administrator with the editor role reviews the locked session in the admin panel and removes the lock. | [Session locks](guides/administer-users-and-locks.md#session-locks) |
| 3:44 | **Reviewed, applied, recorded.** The developer applies the reviewed plan, and the resources are removed with a full audit trail. | [Merge and apply](guides/merge-and-apply.md) |

## Try it yourself

Run the same flow on your own machine with Docker Compose, then point Kumoss at one of your repositories.

[Start the quickstart](quickstart.md)
