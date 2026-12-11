# Terraform providers

Source: https://inditextech.github.io/kumoss/prerelease/main/reference/terraform-providers/

The IaC sidecar launches the Terraform or OpenTofu engine with its entire container environment inherited, so the credentials below are ordinary environment variables set in `services/iac/.env`. This page is the curated, per-scenario minimum for each cloud provider and state backend; the exhaustive list of every variable each provider and backend reads is in [Complete variable reference](#complete-variable-reference) below.

Providers are named here as Terraform names them: by provider type, the last segment of the source address (`azurerm`, `google`, `aws`, `oci`, `kubernetes`, `vsphere`, or any other a root module uses, such as `random` or `helm`). A session uses every provider its root module’s `required_providers` declares.

None of the tables below carries the variable a provider’s scope supplies. Four providers have a scope, answered once per root module and kept in its [manifest](root-module-manifest.md) (`kumoss.yaml`): `azurerm` (subscription), `google` (project), `aws` (account) and `oci` (compartment). The core sends the scope of every one of them the module uses with each request: `ARM_SUBSCRIPTION_ID` and `GOOGLE_PROJECT` in its `env`, and the `aws_account_id` and `compartment_ocid` input variables in its `vars`. A request may add to the container’s environment but never replace a variable already set there, so set the credential variables in each row and leave `ARM_SUBSCRIPTION_ID` and `GOOGLE_PROJECT` unset: a container that sets them has every scoped request refused with `422`. Every other provider (`kubernetes`, `vsphere`, `random`, `helm`…​) runs on the container’s ambient credentials and configuration alone. See [Environment and input variables](api/iac.md#environment-and-input-variables) and [Cloud credentials for the IaC engine](environment-variables.md#iac-cloud-credentials) for where these files fit in the deployment.

## Azure — provider minimum

| Scenario | Required |
| --- | --- |
| Service principal + secret | `ARM_TENANT_ID`, `ARM_CLIENT_ID`, `ARM_CLIENT_SECRET` |
| Service principal + certificate | `ARM_TENANT_ID`, `ARM_CLIENT_ID`, `ARM_CLIENT_CERTIFICATE_PATH`, `ARM_CLIENT_CERTIFICATE_PASSWORD` |
| OIDC (GitHub Actions) | `ARM_USE_OIDC=true`, `ARM_TENANT_ID`, `ARM_CLIENT_ID` |
| OIDC (Azure DevOps) | above, plus `ARM_ADO_PIPELINE_SERVICE_CONNECTION_ID` |
| Managed identity (system-assigned) | `ARM_USE_MSI=true` |
| Managed identity (user-assigned) | `ARM_USE_MSI=true`, `ARM_CLIENT_ID` |
| AKS workload identity | `ARM_USE_AKS_WORKLOAD_IDENTITY=true`, `ARM_CLIENT_ID`, `ARM_TENANT_ID` — plus `AZURE_FEDERATED_TOKEN_FILE`, which the AKS workload-identity webhook sets on the pod |
| Local development (`az login`) | none |

No row carries `ARM_SUBSCRIPTION_ID`, even though azurerm v4+ makes it mandatory: every command carries the `azurerm` scope as `ARM_SUBSCRIPTION_ID` in its `env`, which the sidecar adds to the engine subprocess for that one command. Leave it unset on the container; a request cannot replace a variable the container sets.

OIDC rows leave out `ARM_OIDC_REQUEST_URL`/`_TOKEN` because the CI runner injects them.

Import discovery (`/v1/import/scope-resource-ids`) reads the **credential** variables through `azure-identity` — the subscription it lists comes from the request’s `scope_id`, never from the environment. Three exceptions: the `az login` row has no equivalent (discovery needs a service principal, a managed identity, or a workload identity); the OIDC rows need the assertion itself in `ARM_OIDC_TOKEN` or `ARM_OIDC_TOKEN_FILE_PATH`, because the `ARM_OIDC_REQUEST_URL` exchange the CI runner performs is not reimplemented here; and only the direct `ARM_CLIENT_ID`/`ARM_CLIENT_SECRET` forms are read, not the `ARM_CLIENT_ID_FILE_PATH`/`ARM_CLIENT_SECRET_FILE_PATH` ones the provider also accepts (see [Complete variable reference](#complete-variable-reference)) — a deployment using those runs every command fine and fails discovery with `no Azure credentials configured`. `ARM_ADO_PIPELINE_SERVICE_CONNECTION_ID` is likewise provider-only, and `ARM_ENVIRONMENT` is ignored: discovery talks to the public cloud only.

## AWS — provider minimum

| Scenario | Required |
| --- | --- |
| Static keys | `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_REGION` |
| Temporary or STS credentials | above, plus `AWS_SESSION_TOKEN` |
| Named profile | `AWS_PROFILE`, `AWS_REGION` |
| OIDC (GitHub Actions) | `AWS_REGION` only — the action writes the rest |
| OIDC (manual) | `AWS_ROLE_ARN`, `AWS_WEB_IDENTITY_TOKEN_FILE`, `AWS_REGION` |
| EKS IRSA | `AWS_REGION` only — injected by the webhook |
| EC2 instance role | `AWS_REGION` only |
| ECS task role | `AWS_REGION` only |
| LocalStack | `AWS_ACCESS_KEY_ID=test`, `AWS_SECRET_ACCESS_KEY=test`, `AWS_REGION`, `AWS_ENDPOINT_URL` |

`AWS_REGION` (or `AWS_DEFAULT_REGION`) is required in every row: import discovery needs it, and it is the default region for generated code.

**Account.** Do not set `TF_VAR_aws_account_id`; the core sends the `aws` scope as the `aws_account_id` input variable in the `vars` of every `plan` and `import`, which outranks a `TF_VAR_*` on the container. Kumoss never asks for an `aws_account_id` variable in the inputs form, since the scope fills it. The generated code passes it to the provider, which then refuses any other account:

```hcl
variable "aws_account_id" {
  type = string # no default: the engine supplies it
}

provider "aws" {
  allowed_account_ids = [var.aws_account_id]
}
```

Only code that declares `aws_account_id` and passes it on this way is protected. An existing module with a bare `provider "aws" {}` gets only an "undeclared variable" warning and runs in whatever account the iac container’s credentials belong to: add the variable and `allowed_account_ids = [var.aws_account_id]` to it, or run one iac deployment per AWS account. Generated provider blocks never assume a role. For LocalStack the `aws` scope is its account id, `000000000000`.

**Region.** The region is not part of the scope. The provider takes the first of:

1. the `region` argument of the `provider "aws"` block;
2. `AWS_REGION`, then `AWS_DEFAULT_REGION`, on the iac container;
3. the region of the AWS profile in use.

New generated code sets no provider `region`, so every session that does not name a region lands in the container’s `AWS_REGION`. A request that names one gets the per-resource `region` argument (provider v6) or a provider alias. An existing provider `region` is kept as it is, so with `AWS_REGION=us-east-1` on the container:

```hcl
variable "region" {
  default = "eu-west-1"
}

provider "aws" {
  region = var.region # eu-west-1 wins; AWS_REGION is ignored
}
```

A `region` variable the provider block does not reference changes nothing: the provider falls back to `AWS_REGION`.

**Running the code outside Kumoss.** Code merged to a repository declares `aws_account_id` with no default, so a pipeline that runs it needs `TF_VAR_aws_account_id=<account id>` (and a region) in its own environment.

Import discovery additionally requires AWS Resource Explorer to be enabled for the account, with an aggregator index and a default view. Every row above works for it except LocalStack, which has no Resource Explorer to query, since boto3’s default chain resolves the same credentials the provider does. Two details are discovery’s alone: it reads the region from `AWS_REGION`/`AWS_DEFAULT_REGION` only, so the region a profile names does not satisfy it, and it does not select the account either — it calls STS and fails if the resolved account is not the requested `scope_id`.

## GCP — provider minimum

| Scenario | Required |
| --- | --- |
| Service account key | `GOOGLE_CREDENTIALS` (or `GOOGLE_APPLICATION_CREDENTIALS`) |
| Workload Identity Federation | `GOOGLE_APPLICATION_CREDENTIALS` (WIF config path) |
| WIF plus impersonation | above, plus `GOOGLE_IMPERSONATE_SERVICE_ACCOUNT` |
| GCE, GKE, or Cloud Run attached service account | none |
| Local development (`gcloud auth application-default login`) | none |
| Short-lived token | `GOOGLE_OAUTH_ACCESS_TOKEN` |

`GOOGLE_REGION`/`GOOGLE_ZONE` are optional, but leaving them out forces explicit `region`/`zone` on many resources.

No row carries `GOOGLE_PROJECT` either, for the same reason as `ARM_SUBSCRIPTION_ID` above: every command carries the `google` scope under that name in its `env`. The core sets `GOOGLE_PROJECT` specifically, which outranks the `GOOGLE_CLOUD_PROJECT`/`GCLOUD_PROJECT`/`CLOUDSDK_CORE_PROJECT` aliases (see [Complete variable reference](#complete-variable-reference)), so an ambient alias cannot quietly win. Set the credential variables in each row and leave the project to the request.

Import discovery reads the **credential** variables through `google-auth`, including `GOOGLE_OAUTH_ACCESS_TOKEN` and `GOOGLE_IMPERSONATE_SERVICE_ACCOUNT`, and falls back to application-default credentials exactly as the provider does — so the `gcloud auth application-default login` row works for it too. The project it lists is the request’s `scope_id`; the project that application-default credentials name is deliberately discarded. It needs `cloudasset.googleapis.com` and `cloudresourcemanager.googleapis.com` enabled on that project.

## OCI — provider minimum

| Scenario | Required |
| --- | --- |
| API key | `TF_VAR_tenancy_ocid`, `TF_VAR_user_ocid`, `TF_VAR_fingerprint`, `TF_VAR_private_key_path`, `TF_VAR_region` |
| Config file profile | `TF_VAR_auth=ApiKey` (default), `TF_VAR_config_file_profile` |
| Instance principal | `TF_VAR_auth=InstancePrincipal`, `TF_VAR_region` |
| Resource principal (Functions) | `TF_VAR_auth=ResourcePrincipal` — `OCI_RESOURCE_PRINCIPAL_*` injected by the runtime |
| OKE workload identity | `TF_VAR_auth=OkeWorkloadIdentity`, `TF_VAR_region` |

Do not set `TF_VAR_compartment_ocid`. The `oci` scope is the compartment OCID, and the core sends it as the `compartment_ocid` input variable in the `vars` of every `plan` and `import`, which outranks the container value. It is not a provider setting: it fills the `compartment_ocid` input variable the generated code declares, which Kumoss therefore never asks for in the inputs form.

Nothing confines the provider to a compartment, and the core does not check the plan for it: as with a resource that sets its own `project` on `google`, the scope only reaches code that uses it. The generated code sets `compartment_id = var.compartment_ocid` (or a compartment it creates under it); a hardcoded compartment OCID is planned as written. Code merged to a repository declares `compartment_ocid` with no default, so a pipeline that runs it outside Kumoss needs `TF_VAR_compartment_ocid`.

`TF_VAR_tenancy_ocid` stays in the container, because it belongs to the credential and one deployment serves one tenancy. The API key row already requires it. Add it to the other rows too when requests touch identity resources: the generated code reads it for resources that live in the root compartment (dynamic groups, tenancy-level policies, top-level compartments) and for the home-region lookup behind every identity write (compartments, policies, dynamic groups, groups, tag namespaces), including a compartment nested under the request’s compartment. Other requests do not need it; availability-domain lookups use the request’s compartment.

## Kubernetes — provider minimum

Variable names below are the Terraform `kubernetes` provider’s own, as documented in its registry page; the `helm` provider accepts the same set.

| Scenario | Required |
| --- | --- |
| Kubeconfig file | `KUBE_CONFIG_PATH` (`KUBE_CONFIG_PATHS` for several files); add `KUBE_CTX` to pick a context other than the current one |
| Bearer token | `KUBE_HOST`, `KUBE_TOKEN`, `KUBE_CLUSTER_CA_CERT_DATA` (or `KUBE_INSECURE=true` to skip server certificate verification) |
| In-cluster service account | none — the provider reads the projected service-account token and CA when the sidecar runs inside the cluster it manages |

The `kubernetes` provider has no scope: Kumoss asks for none, and every command runs against whatever cluster the variables above select. A mounted kubeconfig must be readable by the unprivileged user the image runs as (`kumoss`, uid and gid `10001`), and any paths inside it must resolve inside the container.

Import discovery (`/v1/import/scope-resource-ids`) has no Kubernetes implementation and rejects `kubernetes` with `422`; the core never asks for it, since an import round only lists the scopes of `azurerm`, `google` and `aws`.

## VMware vSphere — provider minimum

Variable names below are the `vmware/vsphere` provider’s own (formerly published as `hashicorp/vsphere`); the shipped prompt seeds pin `version = "~> 2.10"`, and the provider runs under both OpenTofu and Terraform.

| Scenario | Required |
| --- | --- |
| vCenter service account | `VSPHERE_SERVER` (the vCenter FQDN), `VSPHERE_USER`, `VSPHERE_PASSWORD` |
| Lab vCenter with a self-signed certificate | above, plus `VSPHERE_ALLOW_UNVERIFIED_SSL=true` |

Leave `VSPHERE_ALLOW_UNVERIFIED_SSL` unset in any other environment. Use a dedicated vCenter service account in an SSO group, holding a custom role scoped to the folders, resource pools, datastores, and networks Kumoss manages; never `administrator@vsphere.local`.

The `vsphere` provider has no scope: Kumoss asks for none, and the generated code names the datacenter itself through a `data "vsphere_datacenter"` data source (an input variable of the root module, if it declares one, is answered in the inputs form like any other). Every command runs against whatever vCenter the variables above point at; the deployment must make that vCenter and the module’s datacenter agree. There is no vSphere state backend: state stays in whichever backend the repository already declares.

Import discovery (`/v1/import/scope-resource-ids`) has no vSphere implementation and rejects `vsphere` with `422`; the core never asks for it, since an import round only lists the scopes of `azurerm`, `google` and `aws`.

> **Note**
> A storage policy does not replace datastore placement.
> `storage_policy_id` is applied in addition to `datastore_id` or
> `datastore_cluster_id`, which the pinned provider still requires on
> every virtual machine; the shipped vSphere prompts instruct the model
> accordingly.

## Backend minimums

### azurerm

| Scenario | Required env |
| --- | --- |
| Storage account key | `ARM_ACCESS_KEY` |
| SAS token | `ARM_SAS_TOKEN` |
| Service principal + Entra ID (RBAC) | `ARM_USE_AZUREAD=true`, `ARM_TENANT_ID`, `ARM_CLIENT_ID`, `ARM_CLIENT_SECRET`, `ARM_SUBSCRIPTION_ID` |
| OIDC + Entra ID | `ARM_USE_OIDC=true`, `ARM_USE_AZUREAD=true`, `ARM_TENANT_ID`, `ARM_CLIENT_ID`, `ARM_SUBSCRIPTION_ID` |
| Managed identity | `ARM_USE_MSI=true`, `ARM_USE_AZUREAD=true`, `ARM_SUBSCRIPTION_ID` |
| Local development (`az login`) | none — plus `ARM_USE_AZUREAD=true` for RBAC-only accounts |

Non-environment HCL always needed: `resource_group_name`, `storage_account_name`, `container_name`, `key`.

Add `subscription_id` too when the state storage account lives in a different subscription than the resources being managed. The backend resolves the account through `ARM_SUBSCRIPTION_ID`, and `init` runs with that variable overlaid from the request’s `azurerm` scope — so a backend that does not name its subscription explicitly looks for the storage account in the **workload’s** subscription and fails. Pin it in the backend block or in the file `IAC_BACKEND_CONFIG` points at. The `ARM_ACCESS_KEY` and `ARM_SAS_TOKEN` rows are unaffected: they address the account directly rather than resolving it through a subscription.

### s3

| Scenario | Required env |
| --- | --- |
| Static keys | `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` |
| Named profile | `AWS_PROFILE` |
| OIDC, IRSA, or instance role | none |
| Separate state account | `AWS_PROFILE` pointing at that account, or `AWS_ROLE_ARN` plus a token file |

Region comes from the backend block’s `region`, not `AWS_REGION` — so a minimal CI setup can need zero backend environment variables. Non-environment HCL: `bucket`, `key`, `region`, and `use_lockfile = true` (Terraform 1.10+) or `dynamodb_table`.

### gcs

| Scenario | Required env |
| --- | --- |
| Service account key | `GOOGLE_BACKEND_CREDENTIALS` or `GOOGLE_CREDENTIALS` |
| Workload Identity Federation | `GOOGLE_APPLICATION_CREDENTIALS` |
| Attached service account, or `gcloud` application-default credentials | none |
| Separate state project | `GOOGLE_BACKEND_CREDENTIALS` or `GOOGLE_IMPERSONATE_SERVICE_ACCOUNT` |

No project or region needed — bucket names are globally unique. Non-environment HCL: `bucket`, `prefix`.

## Copy-paste: typical CI setups

These are the sets for this service. The scope variable is deliberately absent: `ARM_SUBSCRIPTION_ID` and `GOOGLE_PROJECT` arrive in each request’s `env`, which cannot replace a variable the container already sets. Add them only when the engine runs outside this service.

- Azure, GitHub Actions OIDC, RBAC state access
- AWS, GitHub Actions OIDC
- GCP, GitHub Actions WIF

```bash
export ARM_USE_OIDC=true
export ARM_USE_AZUREAD=true
export ARM_TENANT_ID=...
export ARM_CLIENT_ID=...
```

```bash
export AWS_REGION=eu-west-1
# aws-actions/configure-aws-credentials supplies the rest
```

```bash
export GOOGLE_REGION=europe-west1
# google-github-actions/auth sets GOOGLE_APPLICATION_CREDENTIALS
```

## Provider versions in generated code

The shipped prompt seeds pin these majors in **new** workspaces:

| Provider | Constraint |
| --- | --- |
| `hashicorp/aws` | `~> 6.0` |
| `hashicorp/azurerm` | `~> 5.0` |
| `hashicorp/google` | `~> 8.0` |
| `oracle/oci` | `~> 9.0` |
| `hashicorp/kubernetes` | `~> 3.0` |
| `vmware/vsphere` | `~> 2.10` |

A workspace that already pins a provider keeps its pin, and the code generated for it uses that version’s syntax. The engine runs `init` without `-upgrade`, so rewriting the pin would fail against the workspace’s `.terraform.lock.hcl`. For example, a repository on `~> 5.0` of `hashicorp/aws` keeps `~> 5.0` and gets the v5 forms (`data.aws_region.current.name`, not `.region`); moving it to v6 is an upgrade to plan by hand. Pins can be changed in the [prompt seeds](../guides/customize-prompts.md).

## Three things that trip people up

**Azure needs the most variables by a wide margin.** AWS and GCP collapse to one or two variables in keyless CI because their SDKs auto-discover identity and the account or project is either implicit or a single value. Azure always needs tenant plus client plus subscription explicitly — though under this service the subscription arrives with the request rather than from the environment.

**Backend environment variables are usually a subset of provider ones** — with `ARM_ACCESS_KEY` and `GOOGLE_BACKEND_CREDENTIALS` being the deliberate exceptions for splitting identities. If the full provider set is configured, `init` almost always works too; the reverse is not true.

**The scope each request carries reaches the azurerm backend as well**, because the provider and the backend read the same `ARM_SUBSCRIPTION_ID`. Split state — a state account outside the managed subscription — therefore needs `subscription_id` in the backend config, not just provider credentials. GCP has no equivalent problem: the `gcs` backend needs no project.

## Complete variable reference

Every provider and backend environment variable

The tables above are a curated, per-scenario minimum. This section lists every variable each provider and backend reads, grouped by cloud, for cases the minimum sets above do not cover.

=== Azure (`azurerm`, `azuread`, `azapi` — all share the `ARM_` prefix)

| Variable | Group | Purpose |
| --- | --- | --- |
| `ARM_SUBSCRIPTION_ID` | Core | Target subscription. **Mandatory** in provider v4+. Injected per request from the `azurerm` scope — do not set it. |
| `ARM_TENANT_ID` | Core | Entra ID tenant |
| `ARM_CLIENT_ID` | Core | App/service-principal or managed-identity client id |
| `ARM_CLIENT_ID_FILE_PATH` | Core | Read the client id from a file. Provider only — import discovery reads `ARM_CLIENT_ID` |
| `ARM_ENVIRONMENT` | Core | `public`, `usgovernment`, `china`. Provider only — import discovery is public-cloud |
| `ARM_METADATA_HOST` | Core | Custom metadata endpoint (Azure Stack) |
| `ARM_AUXILIARY_TENANT_IDS` | Core | Comma-separated, for cross-tenant |
| `ARM_CLIENT_SECRET` | Service principal + secret | Client secret |
| `ARM_CLIENT_SECRET_FILE_PATH` | Service principal + secret | Read the secret from a file. Provider only — import discovery reads `ARM_CLIENT_SECRET` |
| `ARM_CLIENT_CERTIFICATE` | Service principal + certificate | Base64 PKCS#12 bundle |
| `ARM_CLIENT_CERTIFICATE_PATH` | Service principal + certificate | Path to `.pfx` |
| `ARM_CLIENT_CERTIFICATE_PASSWORD` | Service principal + certificate | Certificate password |
| `ARM_USE_OIDC` | OIDC | Enable OIDC/workload identity federation |
| `ARM_OIDC_TOKEN` | OIDC | ID token value |
| `ARM_OIDC_TOKEN_FILE_PATH` | OIDC | Path to the ID token |
| `ARM_OIDC_REQUEST_URL` | OIDC | Token request URL (GitHub Actions or Azure DevOps) |
| `ARM_OIDC_REQUEST_TOKEN` | OIDC | Bearer token for the above |
| `ARM_ADO_PIPELINE_SERVICE_CONNECTION_ID` | OIDC | Azure DevOps service connection |
| `ARM_USE_MSI` | Managed identity | Enable IMDS authentication |
| `ARM_MSI_ENDPOINT` | Managed identity | Override the IMDS endpoint |
| `ARM_USE_AKS_WORKLOAD_IDENTITY` | AKS | Workload identity in AKS pods |
| `AZURE_FEDERATED_TOKEN_FILE` | AKS | Path of the projected service-account token, set by the AKS workload-identity webhook. Read by the provider and by import discovery (`WorkloadIdentityCredential`) |
| `ARM_USE_CLI` | Local development | Use the `az login` session (default `true`) |
| `ARM_RESOURCE_PROVIDER_REGISTRATIONS` | Behavior | `core`, `extended`, `all`, `none` (v4+) |
| `ARM_SKIP_PROVIDER_REGISTRATION` | Behavior | Deprecated predecessor of the above |
| `ARM_STORAGE_USE_AZUREAD` | Behavior | Entra ID instead of shared keys for the storage data plane |
| `ARM_PARTNER_ID` | Telemetry | Partner attribution GUID |
| `ARM_DISABLE_TERRAFORM_PARTNER_ID` | Telemetry | Opt out |
| `ARM_DISABLE_CORRELATION_REQUEST_ID` | Telemetry | Opt out |

=== AWS (`aws`)

| Variable | Group | Purpose |
| --- | --- | --- |
| `AWS_ACCESS_KEY_ID` | Static keys | Access key |
| `AWS_SECRET_ACCESS_KEY` | Static keys | Secret key |
| `AWS_SESSION_TOKEN` | Static keys | Required for temporary or STS credentials |
| `AWS_REGION` | Core | Region — **mandatory**: the sidecar’s account check needs it, and it is the region for code whose provider block sets none |
| `AWS_DEFAULT_REGION` | Core | Fallback |
| `AWS_PROFILE` | Profiles | Named profile |
| `AWS_SHARED_CREDENTIALS_FILE` | Profiles | Override `~/.aws/credentials` |
| `AWS_CONFIG_FILE` | Profiles | Override `~/.aws/config` |
| `AWS_SDK_LOAD_CONFIG` | Profiles | Legacy (provider v3 only) |
| `AWS_ROLE_ARN` | Assume role / OIDC | Role to assume |
| `AWS_ROLE_SESSION_NAME` | Assume role / OIDC | Session name |
| `AWS_WEB_IDENTITY_TOKEN_FILE` | OIDC | IRSA / GitHub Actions token path |
| `AWS_CONTAINER_CREDENTIALS_RELATIVE_URI` | ECS | Task role |
| `AWS_CONTAINER_CREDENTIALS_FULL_URI` | ECS / EKS Pod Identity | Credential endpoint |
| `AWS_CONTAINER_AUTHORIZATION_TOKEN` | ECS / EKS | Token for the above |
| `AWS_CONTAINER_AUTHORIZATION_TOKEN_FILE` | ECS / EKS | Token from a file |
| `AWS_EC2_METADATA_DISABLED` | IMDS | `true` skips IMDS (faster failures) |
| `AWS_EC2_METADATA_SERVICE_ENDPOINT` | IMDS | Custom IMDS endpoint |
| `AWS_EC2_METADATA_SERVICE_ENDPOINT_MODE` | IMDS | `IPv4` / `IPv6` |
| `AWS_MAX_ATTEMPTS` | Behavior | Retry count |
| `AWS_RETRY_MODE` | Behavior | `legacy`, `standard`, `adaptive` |
| `AWS_CA_BUNDLE` | Behavior | Custom CA for proxies |
| `AWS_ENDPOINT_URL` | Behavior | Global endpoint override |
| `AWS_ENDPOINT_URL_<SERVICE>` | Behavior | Per-service override (LocalStack) |
| `AWS_USE_FIPS_ENDPOINT` | Behavior | FIPS endpoints |
| `AWS_USE_DUALSTACK_ENDPOINT` | Behavior | IPv6 dual-stack |
| `AWS_STS_REGIONAL_ENDPOINTS` | Behavior | `regional` / `legacy` |

No `AWS_ACCOUNT_ID` — the account is implicit in the credential.

=== GCP (`google`, `google-beta`)

| Variable | Group | Purpose |
| --- | --- | --- |
| `GOOGLE_CREDENTIALS` | Key-based | JSON key contents or a path |
| `GOOGLE_CLOUD_KEYFILE_JSON` | Key-based | Alias |
| `GCLOUD_KEYFILE_JSON` | Key-based | Alias |
| `GOOGLE_APPLICATION_CREDENTIALS` | ADC / WIF | Key file or Workload Identity Federation config |
| `GOOGLE_OAUTH_ACCESS_TOKEN` | Token | Short-lived bearer token |
| `GOOGLE_IMPERSONATE_SERVICE_ACCOUNT` | Impersonation | Target service account to impersonate |
| `GOOGLE_PROJECT` | Targeting | Default project — **required** unless set in the provider block. Injected per request from the `google` scope — do not set it. |
| `GOOGLE_CLOUD_PROJECT` | Targeting | Alias |
| `GCLOUD_PROJECT` | Targeting | Alias |
| `CLOUDSDK_CORE_PROJECT` | Targeting | Alias |
| `GOOGLE_REGION` / `GCLOUD_REGION` / `CLOUDSDK_COMPUTE_REGION` | Targeting | Default region |
| `GOOGLE_ZONE` / `GCLOUD_ZONE` / `CLOUDSDK_COMPUTE_ZONE` | Targeting | Default zone |
| `GOOGLE_BILLING_PROJECT` | Quota | Project billed for API calls |
| `USER_PROJECT_OVERRIDE` | Quota | Enables the above |
| `GOOGLE_REQUEST_REASON` | Behavior | Audit log reason string |
| `GOOGLE_REQUEST_TIMEOUT` | Behavior | Per-request timeout |
| `GOOGLE_UNIVERSE_DOMAIN` | Behavior | Non-`googleapis.com` universes (sovereign) |

=== OCI (`oracle/oci`)

An unusual quirk: this provider uses `TF_VAR_*` names as its own environment-variable defaults, which is why OCI examples look different from every other cloud.

| Variable | Group | Purpose |
| --- | --- | --- |
| `TF_VAR_tenancy_ocid` | API key | Tenancy OCID |
| `TF_VAR_user_ocid` | API key | User OCID |
| `TF_VAR_fingerprint` | API key | Public key fingerprint |
| `TF_VAR_private_key_path` | API key | Path to the PEM private key |
| `TF_VAR_private_key` | API key | PEM contents inline |
| `TF_VAR_private_key_password` | API key | Passphrase |
| `TF_VAR_region` | Core | For example `eu-frankfurt-1` |
| `TF_VAR_auth` | Core | `ApiKey`, `SecurityToken`, `InstancePrincipal`, `ResourcePrincipal`, `OkeWorkloadIdentity` |
| `TF_VAR_config_file_profile` | Config file | Profile in `~/.oci/config` |
| `OCI_CONFIG_FILE` / `OCI_CLI_CONFIG_FILE` | Config file | Override the config path |
| `OCI_CLI_PROFILE` | Config file | Profile (SDK/CLI level) |
| `OCI_RESOURCE_PRINCIPAL_VERSION` | Resource principal | Set by the OCI Functions runtime |
| `OCI_RESOURCE_PRINCIPAL_RPST` | Resource principal | Session token |
| `OCI_RESOURCE_PRINCIPAL_PRIVATE_PEM` | Resource principal | Private key |
| `OCI_RESOURCE_PRINCIPAL_REGION` | Resource principal | Region |

Compartment OCID is a **resource** argument, not a provider setting — passed as the `compartment_ocid` input variable. The core sends it in the `vars` of each `plan` and `import` from the `oci` scope; do not set it in the container.

=== Kubernetes (`kubernetes`, `helm`)

Names as documented by the upstream `kubernetes` provider; no scope variable is sent for this provider.

| Variable | Group | Purpose |
| --- | --- | --- |
| `KUBE_CONFIG_PATH` | Kubeconfig | Path to a kubeconfig file |
| `KUBE_CONFIG_PATHS` | Kubeconfig | Several kubeconfig paths, merged |
| `KUBE_CTX` | Kubeconfig | Context to use instead of the current one |
| `KUBE_CTX_AUTH_INFO` | Kubeconfig | Override the context’s user |
| `KUBE_CTX_CLUSTER` | Kubeconfig | Override the context’s cluster |
| `KUBE_HOST` | Direct | API server URL |
| `KUBE_TOKEN` | Direct | Bearer token |
| `KUBE_USER` / `KUBE_PASSWORD` | Direct | Basic authentication |
| `KUBE_CLIENT_CERT_DATA` / `KUBE_CLIENT_KEY_DATA` | Direct | PEM client certificate and key |
| `KUBE_CLUSTER_CA_CERT_DATA` | Direct | PEM CA bundle of the API server |
| `KUBE_INSECURE` | Direct | Skip server certificate verification |
| `KUBE_TLS_SERVER_NAME` | Direct | Server name for certificate verification |
| `KUBE_PROXY_URL` | Behavior | HTTP proxy for API calls |

=== VMware vSphere (`vmware/vsphere`)

Names as documented by the upstream `vsphere` provider; no scope variable is sent for this provider. The datacenter is a data-source argument, not an environment variable.

| Variable | Group | Purpose |
| --- | --- | --- |
| `VSPHERE_SERVER` | Core | vCenter Server FQDN |
| `VSPHERE_USER` | Core | vCenter user name |
| `VSPHERE_PASSWORD` | Core | vCenter password |
| `VSPHERE_ALLOW_UNVERIFIED_SSL` | Core | Skip certificate verification — lab self-signed certificates only; leave unset otherwise |
| `VSPHERE_PERSIST_SESSION` | Session | Persist vSphere sessions to disk between runs |
| `VSPHERE_VIM_SESSION_PATH` | Session | Directory for persisted VIM (SOAP) sessions |
| `VSPHERE_REST_SESSION_PATH` | Session | Directory for persisted REST sessions |
| `VSPHERE_API_TIMEOUT` | Behavior | API operation timeout, in minutes |

=== Backend storage environment variables

| Variable | Backend | Purpose |
| --- | --- | --- |
| `ARM_SUBSCRIPTION_ID` | azurerm | Subscription of the state storage account. Overlaid from the `azurerm` scope during `init`, so pin `subscription_id` in the backend config for split state |
| `ARM_TENANT_ID` | azurerm | Tenant |
| `ARM_CLIENT_ID` | azurerm | Service principal / managed identity |
| `ARM_CLIENT_SECRET` | azurerm | Service principal secret |
| `ARM_CLIENT_CERTIFICATE_PATH` | azurerm | Service principal certificate |
| `ARM_CLIENT_CERTIFICATE_PASSWORD` | azurerm | Certificate password |
| `ARM_ACCESS_KEY` | azurerm | Storage account key (simplest CI option) |
| `ARM_SAS_TOKEN` | azurerm | SAS token alternative |
| `ARM_USE_AZUREAD` | azurerm | Entra ID authentication to blob instead of keys |
| `ARM_USE_MSI` | azurerm | Managed identity |
| `ARM_MSI_ENDPOINT` | azurerm | Override IMDS |
| `ARM_USE_OIDC` | azurerm | OIDC / Workload Identity Federation |
| `ARM_OIDC_TOKEN` | azurerm | ID token |
| `ARM_OIDC_TOKEN_FILE_PATH` | azurerm | ID token path |
| `ARM_OIDC_REQUEST_URL` | azurerm | Token request URL |
| `ARM_OIDC_REQUEST_TOKEN` | azurerm | Bearer for the above |
| `ARM_USE_AKS_WORKLOAD_IDENTITY` | azurerm | AKS workload identity |
| `ARM_ENVIRONMENT` | azurerm | Cloud environment |
| `ARM_METADATA_HOST` | azurerm | Azure Stack metadata |
| `ARM_SNAPSHOT` | azurerm | Snapshot the blob before writing |
| `AWS_ACCESS_KEY_ID` | s3 | Access key |
| `AWS_SECRET_ACCESS_KEY` | s3 | Secret key |
| `AWS_SESSION_TOKEN` | s3 | Temporary credentials |
| `AWS_REGION` / `AWS_DEFAULT_REGION` | s3 | Bucket region |
| `AWS_PROFILE` | s3 | Named profile (often a **different** one than the provider) |
| `AWS_SHARED_CREDENTIALS_FILE` | s3 | Credentials file path |
| `AWS_CONFIG_FILE` | s3 | Config file path |
| `AWS_ROLE_ARN` | s3 | Role to assume for state access |
| `AWS_WEB_IDENTITY_TOKEN_FILE` | s3 | OIDC token |
| `AWS_CA_BUNDLE` | s3 | Custom CA |
| `AWS_ENDPOINT_URL_S3` | s3 | Custom S3 endpoint (MinIO, OCI Object Storage) |
| `AWS_ENDPOINT_URL_DYNAMODB` | s3 | Custom DynamoDB endpoint (legacy locking) |
| `AWS_ENDPOINT_URL_STS` | s3 | Custom STS endpoint |
| `AWS_S3_ENDPOINT` | s3 | Legacy alias |
| `AWS_DYNAMODB_ENDPOINT` | s3 | Legacy alias |
| `AWS_METADATA_URL` | s3 | Legacy IMDS override |
| `GOOGLE_BACKEND_CREDENTIALS` | gcs | Backend-only credentials (key JSON or path) |
| `GOOGLE_CREDENTIALS` | gcs | Falls back to the provider variable |
| `GOOGLE_APPLICATION_CREDENTIALS` | gcs | ADC / WIF config |
| `GOOGLE_CLOUD_KEYFILE_JSON` | gcs | Alias |
| `GCLOUD_KEYFILE_JSON` | gcs | Alias |
| `GOOGLE_OAUTH_ACCESS_TOKEN` | gcs | Bearer token |
| `GOOGLE_IMPERSONATE_SERVICE_ACCOUNT` | gcs | Impersonation |
| `GOOGLE_ENCRYPTION_KEY` | gcs | Customer-supplied AES-256 key for state |
| `GOOGLE_KMS_ENCRYPTION_KEY` | gcs | Cloud KMS key for state |

=== Caveats worth internalizing

**Backend location is never settable through environment variables.** Only credentials are. `bucket`/`key`, `storage_account_name`/ `container_name`, `bucket`/`prefix` must be literal HCL, `-backend-config=…​`, or a `.tfbackend` file. `TF_VAR_*` does not work for backends because backend blocks are evaluated before variables exist.

```bash
terraform init -backend-config=env/prod.s3.tfbackend
```

**`gcs` needs no project** — the bucket namespace is global. `azurerm` and `s3` both need region or subscription context.

**Backend and provider credentials can, and often should, differ.** `GOOGLE_BACKEND_CREDENTIALS` and `AWS_PROFILE` switching exist precisely for this. Azure has no `ARM_BACKEND_*` equivalent, so separation there means either `ARM_ACCESS_KEY` for the backend (leaving the service-principal variables for the provider) or wrapper scripts that swap the environment between `init` and `plan`.

**Version drift is real.** `ARM_SUBSCRIPTION_ID` became mandatory in azurerm v4; `ARM_SKIP_PROVIDER_REGISTRATION` was superseded; `dynamodb_table` gave way to `use_lockfile`. Treat this section as a working reference and confirm against the registry documentation for the provider version pinned in the deployment.

## Next steps

- [Configure state backends](../guides/configure-state-backends.md) for how these credentials fit into the backend model Kumoss chooses.
- [Environment variables and secrets](environment-variables.md) for every other variable the stack reads.
