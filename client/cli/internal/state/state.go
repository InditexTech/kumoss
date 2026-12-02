// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

package state

// State is kumoss.yaml: the answers that survive a run. Secrets, the cloud and
// engine structs and every credential map are yaml:"-" and never reach it.
type State struct {
	SchemaVersion int           `yaml:"schema_version" json:"schema_version"`
	LLM           LLM           `yaml:"llm"            json:"llm"`
	Git           Git           `yaml:"git"            json:"git"`
	Cloud         Cloud         `yaml:"cloud,omitempty" json:"cloud,omitempty"`
	Engine        Engine        `yaml:"-"              json:"-"`
	Storage       Storage       `yaml:"storage"        json:"storage"`
	Mapping       Mapping       `yaml:"mapping"        json:"mapping"`
	Notifications Notifications `yaml:"notifications"  json:"notifications"`
	Secrets       Secrets       `yaml:"-"              json:"-"`
}

type LLM struct {
	// Providers is every picked row's prefix: one fills both model roles, two
	// split them. Wizard-only, derived from the two model ids on load, never
	// persisted, so one parser (state.Load) owns it.
	Providers []string `yaml:"-" json:"-"`

	Model      string `yaml:"model" json:"model"`             // → config.yaml llm.model
	SmallModel string `yaml:"small_model" json:"small_model"` // → config.yaml llm.small_model

	// Pointers so "unset" and "zero" stay distinct: nil keeps the repo's value.
	// As plain floats, temperature 0 read as "never asked" and was unreachable.
	Temperature *float64 `yaml:"temperature,omitempty" json:"temperature,omitempty"` // → llm.temperature

	// The completion cap and the per-call timeout. Not persisted, for the
	// reason the commit author is not: the wizard does not ask for them, so
	// config.yaml is where they are set. Recorded here, a value from an
	// install that was asked would be loaded back and written over a file
	// tuned by hand, and `kumoss run` would report the difference as drift
	// whose named fix reopens a form that no longer has the fields.
	MaxOutputTokens *int     `yaml:"-" json:"-"` // → llm.max_output_tokens
	Timeout         *float64 `yaml:"-" json:"-"` // → llm.timeout

	// → core/.env: provider credential vars keyed by ENV-VAR NAME (e.g.
	Credentials map[string]string `yaml:"-" json:"-"`
}

type Git struct {
	Provider string `yaml:"provider" json:"provider"` // → config.yaml git.provider (GITHUB | AZURE_DEVOPS | GITLAB)

	// The commit author. Not persisted: the wizard does not ask for it, so
	// config.yaml is the only place it is set, and recording a copy here
	// would be a second answer to the same question — one that a load would
	// then write back over the file. Blank is what leaves the file's own
	// value alone.
	AuthorName  string `yaml:"-" json:"-"` // → config.yaml git.author_name
	AuthorEmail string `yaml:"-" json:"-"` // → config.yaml git.author_email

	// → core/.env: GIT_USER and GIT_TOKEN. The token is a secret.
	User  string `yaml:"-" json:"-"`
	Token string `yaml:"-" json:"-"`
}

// Cloud feeds the renderer. Persisted, minus the secrets: without it a
// reconfigure re-asked every credential and dropped the iac mount block.
type Cloud struct {
	AWS        *AWSAuth        `yaml:"aws,omitempty" json:"aws,omitempty"`
	Azure      *AzureAuth      `yaml:"azure,omitempty" json:"azure,omitempty"`
	GCP        *GCPAuth        `yaml:"gcp,omitempty" json:"gcp,omitempty"`
	OCI        *OCIAuth        `yaml:"oci,omitempty" json:"oci,omitempty"`
	Kubernetes *KubernetesAuth `yaml:"kubernetes,omitempty" json:"kubernetes,omitempty"`
}

// AWSAuth → services/iac/.env AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY / AWS_REGION
// (or AWS_PROFILE, which mounts ~/.aws read-only).
type AWSAuth struct {
	Method    string `yaml:"method,omitempty" json:"method,omitempty"`   // "static" | "profile"
	AccessKey string `yaml:"-" json:"-"`                                 // → AWS_ACCESS_KEY_ID (secret)
	SecretKey string `yaml:"-" json:"-"`                                 // → AWS_SECRET_ACCESS_KEY (secret)
	Region    string `yaml:"region,omitempty" json:"region,omitempty"`   // → AWS_REGION
	Profile   string `yaml:"profile,omitempty" json:"profile,omitempty"` // → AWS_PROFILE
}

// AzureAuth → services/iac/.env ARM_TENANT_ID / ARM_CLIENT_ID / ARM_CLIENT_SECRET.
type AzureAuth struct {
	TenantID     string `yaml:"tenant_id,omitempty" json:"tenant_id,omitempty"` // → ARM_TENANT_ID
	ClientID     string `yaml:"client_id,omitempty" json:"client_id,omitempty"` // → ARM_CLIENT_ID
	ClientSecret string `yaml:"-" json:"-"`                                     // → ARM_CLIENT_SECRET (secret)
}

// GCPAuth → services/iac/.env. A key file is mounted read-only; the inline
// JSON is the same key in the variable and needs no mount.
type GCPAuth struct {
	Method  string `yaml:"method,omitempty" json:"method,omitempty"`     // "file" | "json"
	KeyFile string `yaml:"key_file,omitempty" json:"key_file,omitempty"` // host path → GOOGLE_APPLICATION_CREDENTIALS
	// InlineJSON → GOOGLE_CREDENTIALS (secret), for a host with no file to
	// mount. The repo's env.sample documents this form.
	InlineJSON string `yaml:"-" json:"-"`
}

// OCIAuth → services/iac/.env OCI_CONFIG_FILE (host path, mounted read-only).
type OCIAuth struct {
	ConfigPath string `yaml:"config_path,omitempty" json:"config_path,omitempty"`
}

// KubernetesAuth → services/iac/.env KUBE_CONFIG_PATH (host path, mounted read-only).
type KubernetesAuth struct {
	KubeconfigPath string `yaml:"kubeconfig_path,omitempty" json:"kubeconfig_path,omitempty"`
}

// Engine is the IaC engine the stack runs.
type Engine struct {
	Binary string `yaml:"-" json:"-"` // → services/iac/.env IAC_BINARY (tofu | terraform)
}

// Storage model discriminators. They are the CLI's own, not config keys, and
// each one maps to exactly one storage.provider.
const (
	StorageBundled       = "bundled"        // the RustFS container Kumoss ships
	StorageExternalS3    = "external_s3"    // any S3 API
	StorageExternalAzure = "external_azure" // an Azure Storage Account
)

// Storage maps to config.yaml's `storage:` block. Its credentials are env vars
// in core/.env, or services/iac/.env for a repository-declared backend.
type Storage struct {
	// CLI discriminator, not a config key. Drives Provider and whether
	// TerraformStateBucket is empty.
	//
	// Persisted, and re-derived from Provider when an older file carries
	// none: the forms, the renderer and the drift report all branch on it, so
	// a load that lost it treated an external store as the bundled one and
	// rewrote the provider with it.
	Model string `yaml:"model,omitempty" json:"model,omitempty"`

	Provider             string `yaml:"provider,omitempty" json:"provider,omitempty"`                             // → storage.provider: RUSTFS | S3 | STORAGE_ACCOUNT
	Bucket               string `yaml:"bucket,omitempty" json:"bucket,omitempty"`                                 // → storage.bucket (artifacts)
	TerraformStateBucket string `yaml:"terraform_state_bucket,omitempty" json:"terraform_state_bucket,omitempty"` // → storage.terraform_state_bucket ("" = repository-declared)
	Region               string `yaml:"region,omitempty" json:"region,omitempty"`                                 // → storage.region (ignored by STORAGE_ACCOUNT)
	EndpointURL          string `yaml:"endpoint_url,omitempty" json:"endpoint_url,omitempty"`                     // → storage.endpoint_url (in-cluster)
	PublicEndpointURL    string `yaml:"public_endpoint_url,omitempty" json:"public_endpoint_url,omitempty"`       // → storage.public_endpoint_url (browser-facing)

	// → core/.env, keyed by env-var name. Blank for S3: a static key would
	// defeat boto3's default chain.
	Credentials map[string]string `yaml:"-" json:"-"`

	// → services/iac/.env: backend credential variables for the repository-declared model.
	BackendCredentials map[string]string `yaml:"-" json:"-"`

	// ConsoleEnabled turns on the bundled RustFS web console. Only the
	// bundled model has one; the compose override publishes its port and
	// sets RUSTFS_CONSOLE_ENABLE. Not a config.yaml key: the core never
	// talks to the console, only to the S3 API.
	ConsoleEnabled bool `yaml:"console_enabled,omitempty" json:"console_enabled,omitempty"`
}

// Mapping is the bundled repository-mapping sidecar.
type Mapping struct {
	Enabled bool `yaml:"enabled" json:"enabled"` // → config.yaml services.mapping.enabled

	// → services/mapping/.env MAPPING_PREFIX_IDENTIFIER. Optional: empty
	// resolves full https:// URLs only, and bare names then answer 404.
	Prefix string `yaml:"prefix,omitempty" json:"prefix,omitempty"`
}

type Notifications struct {
	Enabled bool `yaml:"enabled" json:"enabled"` // → config.yaml services.notifications.enabled

	// → SLACK_WEBHOOK_URL (secret). The service refuses to start without it,
	// so Enabled is only written when this is set.
	SlackWebhookURL string `yaml:"-" json:"-"`
}

// Copy returns a deep copy, so a section edit can be diffed against the
// original before anything is written.
func (s *State) Copy() *State {
	c := *s
	c.LLM.Credentials = copyMap(s.LLM.Credentials)
	c.Storage.Credentials = copyMap(s.Storage.Credentials)
	c.Storage.BackendCredentials = copyMap(s.Storage.BackendCredentials)
	cloud := Cloud{}
	if s.Cloud.AWS != nil {
		v := *s.Cloud.AWS
		cloud.AWS = &v
	}
	if s.Cloud.Azure != nil {
		v := *s.Cloud.Azure
		cloud.Azure = &v
	}
	if s.Cloud.GCP != nil {
		v := *s.Cloud.GCP
		cloud.GCP = &v
	}
	if s.Cloud.OCI != nil {
		v := *s.Cloud.OCI
		cloud.OCI = &v
	}
	if s.Cloud.Kubernetes != nil {
		v := *s.Cloud.Kubernetes
		cloud.Kubernetes = &v
	}
	c.Cloud = cloud
	if s.LLM.Temperature != nil {
		v := *s.LLM.Temperature
		c.LLM.Temperature = &v
	}
	if s.LLM.MaxOutputTokens != nil {
		v := *s.LLM.MaxOutputTokens
		c.LLM.MaxOutputTokens = &v
	}
	if s.LLM.Timeout != nil {
		v := *s.LLM.Timeout
		c.LLM.Timeout = &v
	}
	return &c
}

func copyMap(m map[string]string) map[string]string {
	if m == nil {
		return nil
	}
	out := make(map[string]string, len(m))
	for k, v := range m {
		out[k] = v
	}
	return out
}

// Secrets are generated, never user-supplied, never serialised.
type Secrets struct {
	// → core/.env and the matching sidecar .env (must be byte-identical).
	IACToken           string // KUMOSS_IAC_TOKEN
	NotificationsToken string // KUMOSS_NOTIFICATIONS_TOKEN
	MappingToken       string // KUMOSS_MAPPING_TOKEN
	AuthzToken         string // KUMOSS_AUTHZ_TOKEN

	// → core/.env. Never generated: docker-compose.yml fixes these, so they
	// come from the env sample and Fill carries them over on reconfigure.
	CoreDBPassword string // embedded in KUMOSS_SQL_DATABASE_URL
	// CoreDBURL is that variable whole, kept verbatim rather than rebuilt
	// from the password: an install pointed at a Postgres of its own must
	// keep the host and database it was given.
	CoreDBURL       string // KUMOSS_SQL_DATABASE_URL
	RustFSAccessKey string // RUSTFS_ACCESS_KEY
	RustFSSecretKey string // RUSTFS_SECRET_KEY

	// → core/.env and langfuse.env, which langfuse-web reads. Blank keeps the
	// Compose development pair, the only one a default install ever has.
	LangfusePublicKey string // LANGFUSE_PUBLIC_KEY
	LangfuseSecretKey string // LANGFUSE_SECRET_KEY
}
