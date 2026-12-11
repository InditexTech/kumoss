# Make a request

Source: https://inditextech.github.io/kumoss/prerelease/main/guides/make-a-request/

This guide walks through opening a session in the Kumoss web application: choosing a mode, pointing Kumoss at a repository, and phrasing the request so the filter accepts it as a change.

## Prerequisites

- **An account.** Your administrator gives you access through your organization’s identity provider. On first login you have the `developer` role, which lets you generate infrastructure, open and merge pull requests, and apply your own sessions. Drift remediation needs the `devops` role; ask your administrator (see [Administer users and locks](administer-users-and-locks.md)).
- **A repository URL** that holds Terraform-compatible code and that Kumoss’s service account can clone and push to. Enter the plain `https://` URL; SSH, `file://` and other non-HTTPS URLs, and URLs with a password or token embedded, are rejected.
- **The scope of each cloud provider the root module uses**, the first time anyone works on that module: the Azure subscription ID for `azurerm`, the GCP project ID for `google`, the AWS account ID for `aws`, the OCI compartment OCID for `oci`. You do not pick a provider: Kumoss reads them from the module’s `required_providers`. Other providers (`kubernetes`, `vsphere`, `random`…​) need no scope.
- **Values for the module’s required input variables** that nothing else sets, again only the first time. See [Root module manifest](../reference/root-module-manifest.md).

Kumoss never asks you for cloud or Git credentials. It uses the identity your platform team configured.

## Steps

1. **Choose the mode** in the header drop-down. Most work uses **Generate Infrastructure**. The drift and import modes are shown grayed out with the hint "Requires the devops operation role." if you do not hold that role.
2. **"What do you need?"** Type your request (up to 500 characters) and press Enter. The rotating hints under the field show the expected level of detail, for example "Deploy a PostgreSQL database on Azure" or "Create a virtual network with three subnets".
3. **"What is the repository URL?"** Paste the repository URL, or a name your deployment’s mapping service resolves, such as a project identifier; the session keeps that name and passes it to the IaC service, which may run commands with that project’s credentials. Kumoss clones only its metadata and looks for Terraform roots among the files committed on the default branch: directories that hold `.tf` files, skipping `modules`, `examples`, and `.terraform` folders, and keeping those with a `main.tf`-style marker or a `.tfvars` file (the exact rules and examples are in [Repository layout](../reference/repository-layout.md#terraform-roots)). This is the step that takes a few seconds ("Scanning repository…​").
4. **"Which root module?"** If the repository has more than one Terraform root, pick the directory to work in. With exactly one root this step is skipped. If none is found you see "No root modules found in this repository. Please check the repository and try again." — usually because the `.tf` files are not committed on the default branch or live under a `modules` or `examples` directory. Top-level `.tf` files are offered as the path `.`.
5. **Inputs.** Kumoss checks what the root module needs ("Checking what the root module needs…​"). When it already has everything — the module was set up by an earlier session, or needs nothing — the session starts straight away. Otherwise the form "This root module needs a few values" asks only for what is missing: - **Scopes**: one field per cloud provider of the module that has no scope yet — Subscription ID, Project ID, Account ID, or Compartment OCID. - **Values**: one field per required variable nothing sets, typed after its declaration (JSON for lists and maps). Tick **Secret** to keep a value out of the repository; a variable the code declares sensitive is always a secret. - **Variable files**: the module’s optional `.tfvars` files, if it has any. Picked files apply in the order you pick them (a later file wins), and a variable a picked file sets can be left empty; a value you type wins over the files. The answers are asked once per root module. Plain values and scopes are saved in a `kumoss.yaml` file the session commits next to the module; secrets are kept by Kumoss and only their names are committed. Once the session’s pull request is merged, later sessions on the module ask nothing. If the module changes later (a new required variable, a new cloud provider), only what the change needs is asked.

The session then starts and you are taken to the progress screen.

**Errors at this stage.** The wizard shows "Could not scan repository for root modules. Please try again." when the repository cannot be scanned, whatever the underlying cause, and "Could not read the root module’s inputs. Please try again." when the inputs check fails. Both happen before the session is created. The API response’s `detail` is just as generic — "Repository is not reachable or access was denied." for a missing repository, a refused credential, an unknown host or a timeout alike — so a request cannot be used to probe what sits behind a URL; the Git client’s own text is written only to the core log, where an operator can read it. Check that the URL is reachable and that Kumoss’s service account has access.

Some failures only show once the session has started, and end it `failed` with the reason: a repository that became unreachable, a module that still needs input, or your organization’s authorization service refusing one of the module’s scopes. The authorization check runs once the module’s scopes are known, before anything is saved or committed; in a deployment that has not connected such a service, which is the shipped default, it always passes.

## Writing a request that gets accepted

Every request is first read by a filter that decides whether it is an infrastructure change Kumoss can make. The rules are set by your organization in the prompt registry; the defaults are these.

**Accepted: change requests.** Creating, modifying, or deleting cloud infrastructure managed with Terraform, and questions that resolve directly into such a change. Missing parameters never block a request: naming conventions supply names, resource templates supply settings, and the existing workspace supplies placement (resource group, region, environment). "Create a new storage account", with nothing else, is accepted, and the response states the defaults and assumptions applied.

**Answered, not executed: informational questions.** "Which resources exist in this repository?", "How could this be improved?", "What is the impact of changing X?". Kumoss answers in the chat and the round ends without changes. You can follow up with a change request in the same session.

**Declined**, with the reason shown to you:

| Reason | Example | How to fix it |
| --- | --- | --- |
| Out of scope | "Restart the web server", "What’s the difference between blob and file storage?" | Ask for a Terraform-managed change, or accept that it is a question. |
| Ambiguous target | "Rename the subnet" when the workspace has five subnets | Name the resource: "rename subnet `app-subnet-01` to `app-subnet-web`". |
| Missing referent | "Add a rule to the web firewall" when no firewall exists in the workspace | Create it first, or point at the right repository or path. |

Practical rules:

- **One intent per request.** "Add a private storage account for application logs" is better than a list of six unrelated changes. Use follow-ups for the next step.
- **Name existing resources exactly** when you modify or delete them.
- **Say what matters to you, not how to write HCL.** Size, tier, region, exposure, retention, and naming intent are useful. Kumoss applies your organization’s conventions for the rest.
- **Do not paste secrets.** Request text, the files the agent reads, and the plan are sent to the configured language model and stored in the tracing system. Reference secrets by name or vault path.
- **Prefer additive changes.** A standalone deletion is always denied by the compliance policy, even when you ask for it, and locks the session, see [Resolve a locked session](resolve-a-locked-session.md).

Examples that work well: "Create a private S3 bucket named `demo-platform-logs` with versioning and default encryption for application logs." "Open port 443 from the load balancer subnet to the web security group." "Upgrade the PostgreSQL flexible server in `envs/dev` to 16."

## Next steps

- [Follow a session](follow-a-session.md) once the session starts.
