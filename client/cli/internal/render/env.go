// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

package render

import (
	"bytes"
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"os"
	"sort"
	"strings"

	"github.com/InditexTech/kumoss/client/cli/internal/state"
)

// EnvPaths are the three env files the pipeline writes. A struct, not a slice,
// so the file→vars mapping stays explicit.
type EnvPaths struct {
	Core          string // src/core/.env
	IAC           string // src/services/iac/.env
	Notifications string // src/services/notifications/.env
	Mapping       string // src/services/mapping/.env
}

// Env renders the three .env files from the answers. The key set comes from the
// repo's env.sample files; with Samples nil (the fetch failed) it falls back to
// the built-in key list, which may lag the repo.
type Env struct {
	Samples *Samples
	// Extra holds what the user typed for sample keys with no value and no
	// wizard owner (e.g. SLACK_WEBHOOK_URL).
	Extra map[string]string
}

// Write writes the env files, generating onto s only the secrets still empty.
// It never rotates: the caller clears what the user chose to regenerate.
func (e *Env) Write(p EnvPaths, s *state.State) error {
	// Files generates onto s, so call it once and write what it returned.
	files := e.Files(p, s)
	for path, vars := range files {
		if err := writeEnv(path, vars); err != nil {
			return err
		}
	}
	return nil
}

// Files returns what Write would produce, keyed by path, without touching the
// disk. It generates the same tokens onto s, so a dry run shows real content.
func (e *Env) Files(p EnvPaths, s *state.State) map[string]map[string]string {
	e.generate(s)
	return e.files(p, s)
}

// RenderEnvFile returns the bytes writeEnv would write.
func RenderEnvFile(vars map[string]string) []byte {
	keys := make([]string, 0, len(vars))
	for k := range vars {
		keys = append(keys, k)
	}
	sort.Strings(keys)

	var b strings.Builder
	for _, k := range keys {
		b.WriteString(k)
		b.WriteByte('=')
		b.WriteString(vars[k])
		b.WriteByte('\n')
	}
	return []byte(b.String())
}

// LoadSecrets reads the secrets already in the env files, so the caller can
// offer to rotate them. False when no file exists yet (a fresh install).
func LoadSecrets(p EnvPaths) (state.Secrets, bool) {
	var s state.Secrets
	found := false
	for _, path := range []string{p.Core, p.IAC, p.Notifications} {
		vars := ReadEnv(path)
		if len(vars) == 0 {
			continue
		}
		found = true
		s.IACToken = first(s.IACToken, vars["KUMOSS_IAC_TOKEN"])
		s.NotificationsToken = first(s.NotificationsToken, vars["KUMOSS_NOTIFICATIONS_TOKEN"])
		s.MappingToken = first(s.MappingToken, vars["KUMOSS_MAPPING_TOKEN"])
		s.AuthzToken = first(s.AuthzToken, vars["KUMOSS_AUTHZ_TOKEN"])
		s.RustFSAccessKey = first(s.RustFSAccessKey, vars["RUSTFS_ACCESS_KEY"])
		s.RustFSSecretKey = first(s.RustFSSecretKey, vars["RUSTFS_SECRET_KEY"])
		s.LangfusePublicKey = first(s.LangfusePublicKey, vars["LANGFUSE_PUBLIC_KEY"])
		s.LangfuseSecretKey = first(s.LangfuseSecretKey, vars["LANGFUSE_SECRET_KEY"])
		s.CoreDBURL = first(s.CoreDBURL, vars["KUMOSS_SQL_DATABASE_URL"])
		if pw := dbPassword(vars["KUMOSS_SQL_DATABASE_URL"]); pw != "" {
			s.CoreDBPassword = first(s.CoreDBPassword, pw)
		}
	}
	return s, found
}

// FillCloud reads back from services/iac/.env the cloud credentials that are
// never written to kumoss.yaml. Without it a reconfigure or `config cloud`
// opens the forms blank and the next write drops the key.
func FillCloud(s *state.State, p EnvPaths) {
	vars := ReadEnv(p.IAC)
	if len(vars) == 0 {
		return
	}
	if a := s.Cloud.AWS; a != nil {
		a.AccessKey = first(a.AccessKey, vars["AWS_ACCESS_KEY_ID"])
		a.SecretKey = first(a.SecretKey, vars["AWS_SECRET_ACCESS_KEY"])
	}
	if a := s.Cloud.Azure; a != nil {
		a.ClientSecret = first(a.ClientSecret, vars["ARM_CLIENT_SECRET"])
	}
	if a := s.Cloud.GCP; a != nil {
		a.InlineJSON = first(a.InlineJSON, vars["GOOGLE_CREDENTIALS"])
	}
}

// Fill copies LoadSecrets' result onto s, leaving the keys in rotate empty so
// Write generates fresh ones.
func Fill(s *state.State, existing state.Secrets, rotate []string) {
	keep := func(key, value string) string {
		for _, r := range rotate {
			if r == key {
				return ""
			}
		}
		return value
	}
	s.Secrets.IACToken = keep("KUMOSS_IAC_TOKEN", existing.IACToken)
	s.Secrets.NotificationsToken = keep("KUMOSS_NOTIFICATIONS_TOKEN", existing.NotificationsToken)
	s.Secrets.MappingToken = keep("KUMOSS_MAPPING_TOKEN", existing.MappingToken)
	s.Secrets.AuthzToken = keep("KUMOSS_AUTHZ_TOKEN", existing.AuthzToken)
	// These two are the only secrets a form asks for rather than generating,
	// so an answer just collected wins over whatever the old files hold.
	// Assigning outright would throw away the key the user had typed.
	s.Secrets.RustFSAccessKey = first(s.Secrets.RustFSAccessKey, keep("RUSTFS_ACCESS_KEY", existing.RustFSAccessKey))
	s.Secrets.RustFSSecretKey = first(s.Secrets.RustFSSecretKey, keep("RUSTFS_SECRET_KEY", existing.RustFSSecretKey))
	s.Secrets.LangfusePublicKey = first(s.Secrets.LangfusePublicKey, keep("LANGFUSE_PUBLIC_KEY", existing.LangfusePublicKey))
	s.Secrets.LangfuseSecretKey = first(s.Secrets.LangfuseSecretKey, keep("LANGFUSE_SECRET_KEY", existing.LangfuseSecretKey))
	s.Secrets.CoreDBPassword = keep("KUMOSS_SQL_DATABASE_URL", existing.CoreDBPassword)
	s.Secrets.CoreDBURL = keep("KUMOSS_SQL_DATABASE_URL", existing.CoreDBURL)
}

// generate fills every empty token with 32 random bytes, hex-encoded. The
// Postgres password and RustFS keys are not generated: docker-compose.yml
// hardcodes them, so a random value could never match the containers.
func (e *Env) generate(s *state.State) {
	s.Secrets.IACToken = first(s.Secrets.IACToken, randomHex())
	s.Secrets.NotificationsToken = first(s.Secrets.NotificationsToken, randomHex())
	// Mapping is on by default and the core refuses to boot when it is enabled
	// with a blank token, so mint one even before the section turns it off.
	s.Secrets.MappingToken = first(s.Secrets.MappingToken, randomHex())
	// Authz stays empty: contracts-only, and no bundled service reads it.
}

// files maps each env file to its vars, from the samples when they were
// fetched and from the built-in key list otherwise.
func (e *Env) files(p EnvPaths, s *state.State) map[string]map[string]string {
	if e.Samples == nil {
		return e.fallbackFiles(p, s)
	}
	// Each file gets only its own vars: a var belongs to the file whose sample
	// declares it, plus the core keys and the bearer token core and that sidecar
	// must share. Without this every cloud or LLM credential landed in all three.
	owned := e.owned(s)
	core := append([]string{"KUMOSS_IAC_TOKEN", "KUMOSS_NOTIFICATIONS_TOKEN"}, coreOnly...)
	// LLM credential names come from the provider table, so they are whatever
	// the wizard collected, not a list here.
	for k := range s.LLM.Credentials {
		core = append(core, k)
	}
	// Likewise the cloud vars, which only the iac engine reads. Merged over
	// owned so a key the model also uses (Bedrock and the AWS cloud share
	// AWS_ACCESS_KEY_ID) carries the infrastructure value into this file, while
	// core keeps the model's.
	iac := []string{"KUMOSS_IAC_TOKEN"}
	for k := range CloudVars(s.Cloud) {
		iac = append(iac, k)
	}
	iacOwned := make(map[string]string, len(owned)+len(CloudVars(s.Cloud)))
	for k, v := range owned {
		iacOwned[k] = v
	}
	for k, v := range CloudVars(s.Cloud) {
		iacOwned[k] = v
	}
	return map[string]map[string]string{
		p.Core:          resolveSample(e.Samples.Core, owned, e.Extra, core),
		p.IAC:           resolveSample(e.Samples.IAC, iacOwned, e.Extra, iac),
		p.Notifications: resolveSample(e.Samples.Notifications, owned, e.Extra, []string{"KUMOSS_NOTIFICATIONS_TOKEN"}),
		p.Mapping:       resolveSample(e.Samples.Mapping, owned, e.Extra, []string{"KUMOSS_MAPPING_TOKEN"}),
	}
}

// coreOnly are the vars no sidecar sample declares but core always reads.
var coreOnly = []string{
	"KUMOSS_MAPPING_TOKEN", "KUMOSS_AUTHZ_TOKEN", "GIT_USER", "GIT_TOKEN",
	"RUSTFS_ACCESS_KEY", "RUSTFS_SECRET_KEY", "KUMOSS_SQL_DATABASE_URL",
	"STORAGE_ACCOUNT_KEY",
}

// ownedKey reports whether the wizard owns the key, blank value included.
func ownedKey(owned map[string]string, key string) bool {
	_, ok := owned[key]
	return ok
}

// resolveSample resolves one env file: wizard value, then the sample's, then
// the user's Extra. Every sample key appears even when all three are empty.
//
// Collected credentials are appended even when the sample omits them: LLM and
// cloud vars are provider-specific and appear there only as commented examples,
// so iterating the sample alone dropped every one (VERTEXAI_*, ANTHROPIC_*…).
// extraKeys is how each file keeps only the keys that are its own.
func resolveSample(sample *Sample, owned, extra map[string]string, extraKeys []string) map[string]string {
	if sample == nil {
		// A sample that failed to fetch, or a caller that does not know the
		// file: extraKeys alone decide the content.
		sample = &Sample{}
	}
	vars := make(map[string]string, len(sample.Vars))
	seen := make(map[string]bool, len(sample.Vars))
	for _, v := range sample.Vars {
		seen[v.Key] = true
		switch {
		case owned[v.Key] != "" || ownedKey(owned, v.Key):
			vars[v.Key] = owned[v.Key]
		case v.Value != "":
			vars[v.Key] = v.Value
		default:
			vars[v.Key] = extra[v.Key]
		}
	}
	allowed := make(map[string]bool, len(extraKeys))
	for _, k := range extraKeys {
		allowed[k] = true
	}
	for k, v := range owned {
		if !seen[k] && v != "" && allowed[k] {
			vars[k] = v
		}
	}
	return vars
}

// ReservedCoreKeys are the core/.env keys owned() takes from a state field of
// their own, rather than from the credential maps.
//
// A caller refilling those maps from the file on disk has to skip them. The
// maps are keyed by whatever the file holds, owned() merges them last, and a
// stale copy therefore wins over the field: a token cleared for rotation came
// back as the value it was supposed to replace.
//
// Cloud variables are deliberately absent. AWS_ACCESS_KEY_ID in core/.env is
// Bedrock's model credential, which the LLM map owns; the cloud's copy of it
// lives in the iac file, and ReservedIACKeys covers it there.
func ReservedCoreKeys() []string {
	return []string{
		"KUMOSS_IAC_TOKEN",
		"KUMOSS_NOTIFICATIONS_TOKEN",
		"KUMOSS_MAPPING_TOKEN",
		"KUMOSS_AUTHZ_TOKEN",
		"GIT_USER",
		"GIT_TOKEN",
		"LANGFUSE_PUBLIC_KEY",
		"LANGFUSE_SECRET_KEY",
		"RUSTFS_ACCESS_KEY",
		"RUSTFS_SECRET_KEY",
		"KUMOSS_SQL_DATABASE_URL",
	}
}

// ReservedIACKeys is ReservedCoreKeys for services/iac/.env: the bearer token,
// the engine answer, and every cloud variable, which FillCloud restores into
// s.Cloud. Swept into the backend-credential map instead, a cloud variable the
// user moved away from — a static key after switching to a profile — would be
// written back from the map the next time the file is rendered.
func ReservedIACKeys() []string {
	return append([]string{"KUMOSS_IAC_TOKEN", "IAC_BINARY"}, CloudEnvKeys()...)
}

// CloudEnvKeys is every variable CloudVars can write, whichever cloud and
// method was picked. Keep in step with it.
func CloudEnvKeys() []string {
	return []string{
		"AWS_ACCESS_KEY_ID",
		"AWS_SECRET_ACCESS_KEY",
		"AWS_REGION",
		"AWS_PROFILE",
		"AWS_SHARED_CREDENTIALS_FILE",
		"AWS_CONFIG_FILE",
		"ARM_TENANT_ID",
		"ARM_CLIENT_ID",
		"ARM_CLIENT_SECRET",
		"GOOGLE_CREDENTIALS",
		"GOOGLE_APPLICATION_CREDENTIALS",
		"OCI_CONFIG_FILE",
		"KUBE_CONFIG_PATH",
	}
}

// owned maps every env key the wizard collects to its value, which wins over
// the sample. Credentials drop their blank entries so an empty value cannot
// shadow a sample default; secrets and cloud vars keep theirs, since an empty
// var is how the stack says "not configured".
//
// KUMOSS_SQL_DATABASE_URL and the RUSTFS keys are here only once an install
// has them: the values that match the containers docker-compose.yml starts
// come from the sample, so a fresh install takes the sample's, and a later
// render keeps what the file already held. `kumoss config` renders from the
// env files on disk with their values dropped, so a key nothing owns is
// written blank — which is how the database URL was emptied by a section
// edit that had nothing to do with it.
func (e *Env) owned(s *state.State) map[string]string {
	// Every key is set even when blank, or the sample's dev-*-token placeholder
	// would win for a secret the wizard deliberately left empty.
	owned := map[string]string{
		"KUMOSS_NOTIFICATIONS_TOKEN": s.Secrets.NotificationsToken,
		"KUMOSS_IAC_TOKEN":           s.Secrets.IACToken,
		"KUMOSS_MAPPING_TOKEN":       s.Secrets.MappingToken,
		"KUMOSS_AUTHZ_TOKEN":         s.Secrets.AuthzToken,
		"GIT_USER":                   s.Git.User,
		"GIT_TOKEN":                  s.Git.Token,
		"IAC_BINARY":                 s.Engine.Binary,
		"SLACK_WEBHOOK_URL":          s.Notifications.SlackWebhookURL,
		"MAPPING_PREFIX_IDENTIFIER":  s.Mapping.Prefix,
	}
	// LLM credentials, keyed by env-var name. Blanks skipped, as below.
	for k, v := range s.LLM.Credentials {
		if v != "" {
			owned[k] = v
		}
	}
	// The Langfuse pair, when a form collected one. Blank is left to the
	// sample, whose development pair is what the stack provisions.
	if s.Secrets.LangfusePublicKey != "" {
		owned["LANGFUSE_PUBLIC_KEY"] = s.Secrets.LangfusePublicKey
	}
	if s.Secrets.LangfuseSecretKey != "" {
		owned["LANGFUSE_SECRET_KEY"] = s.Secrets.LangfuseSecretKey
	}
	// The bundled store's own keys, when a form collected them. Blank is left
	// to the sample, whose value is the container's built-in default; writing
	// an empty one would make the core and the container disagree.
	if s.Secrets.RustFSAccessKey != "" {
		owned["RUSTFS_ACCESS_KEY"] = s.Secrets.RustFSAccessKey
	}
	if s.Secrets.RustFSSecretKey != "" {
		owned["RUSTFS_SECRET_KEY"] = s.Secrets.RustFSSecretKey
	}
	// The database URL an install already has, verbatim. Blank is left to the
	// sample, whose value is the one compose's Postgres answers on.
	if s.Secrets.CoreDBURL != "" {
		owned["KUMOSS_SQL_DATABASE_URL"] = s.Secrets.CoreDBURL
	}
	// Object-storage credentials (STORAGE_ACCOUNT_KEY). Blanks skipped so they
	// cannot shadow a sample default the user never overrode.
	for k, v := range s.Storage.Credentials {
		if v != "" {
			owned[k] = v
		}
	}
	for k, v := range CloudVars(s.Cloud) {
		// A credential the model also uses keeps the model's value. Bedrock and
		// the AWS cloud share AWS_ACCESS_KEY_ID and AWS_SECRET_ACCESS_KEY: the
		// core runs on the model's identity, and configuring IaC access must
		// not move the LLM onto the infrastructure account. The iac file still
		// gets the cloud value, which files() adds from CloudVars separately.
		if _, taken := s.LLM.Credentials[k]; !taken {
			owned[k] = v
		}
	}
	for k, v := range s.Storage.BackendCredentials {
		if v != "" {
			owned[k] = v
		}
	}
	return owned
}

// fallbackFiles is the built-in key list, used only when the sample fetch
// failed. It mirrors the samples at the time of writing and can lag them.
func (e *Env) fallbackFiles(p EnvPaths, s *state.State) map[string]map[string]string {
	owned := e.owned(s)
	core := map[string]string{
		"KUMOSS_NOTIFICATIONS_TOKEN": owned["KUMOSS_NOTIFICATIONS_TOKEN"],
		"KUMOSS_IAC_TOKEN":           owned["KUMOSS_IAC_TOKEN"],
		"GIT_USER":                   owned["GIT_USER"],
		"GIT_TOKEN":                  owned["GIT_TOKEN"],
		// Not generated: only these match the containers compose starts.
		"RUSTFS_ACCESS_KEY":       first(s.Secrets.RustFSAccessKey, "rustfsadmin"),
		"RUSTFS_SECRET_KEY":       first(s.Secrets.RustFSSecretKey, "rustfsadmin"),
		"KUMOSS_SQL_DATABASE_URL": databaseURL(first(s.Secrets.CoreDBPassword, "postgres")),
	}
	for k, v := range s.LLM.Credentials {
		core[k] = v
	}
	// Blank storage credentials must not overwrite the defaults set above.
	for k, v := range s.Storage.Credentials {
		if v != "" {
			core[k] = v
		}
	}

	iac := map[string]string{
		"KUMOSS_IAC_TOKEN": s.Secrets.IACToken,
		"IAC_BINARY":       s.Engine.Binary,
	}
	for k, v := range CloudVars(s.Cloud) {
		iac[k] = v
	}
	for k, v := range s.Storage.BackendCredentials {
		iac[k] = v
	}

	notifications := map[string]string{
		"KUMOSS_NOTIFICATIONS_TOKEN": s.Secrets.NotificationsToken,
		"LOG_LEVEL":                  "INFO",
	}
	// Carried here too, or a failed sample fetch writes the notifications file
	// without its one required var.
	if v := s.Notifications.SlackWebhookURL; v != "" {
		notifications["SLACK_WEBHOOK_URL"] = v
	}

	mapping := map[string]string{
		"KUMOSS_MAPPING_TOKEN": s.Secrets.MappingToken,
		"LOG_LEVEL":            "INFO",
	}
	if v := s.Mapping.Prefix; v != "" {
		mapping["MAPPING_PREFIX_IDENTIFIER"] = v
	}
	return map[string]map[string]string{
		p.Core:          core,
		p.IAC:           iac,
		p.Notifications: notifications,
		p.Mapping:       mapping,
	}
}

// CloudVars flattens the picked clouds into the iac env vars; the cloud step
// nils the rest.
func CloudVars(c state.Cloud) map[string]string {
	vars := map[string]string{}
	if a := c.AWS; a != nil {
		if a.Method == "profile" {
			// AWS_PROFILE alone would read the image's own empty ~/.aws,
			// which the mount never reaches. Both files are pointed at the
			// mount: a profile is often declared only in config, where SSO,
			// assume-role and the profile's own region live, and leaving
			// AWS_CONFIG_FILE out sends the SDK back to the empty ~/.aws for
			// half the answer.
			//
			// A blank profile name writes neither: IACMounts adds no mount
			// without one, and pointing the SDK at a path nothing mounted
			// fails further from the cause than falling back to the
			// container's own credential chain.
			if a.Profile != "" {
				vars["AWS_SHARED_CREDENTIALS_FILE"] = ContainerAWSProfile + "/credentials"
				vars["AWS_CONFIG_FILE"] = ContainerAWSProfile + "/config"
				vars["AWS_PROFILE"] = a.Profile
			}
		} else {
			vars["AWS_ACCESS_KEY_ID"] = a.AccessKey
			vars["AWS_SECRET_ACCESS_KEY"] = a.SecretKey
		}
		vars["AWS_REGION"] = a.Region
	}
	if a := c.Azure; a != nil {
		vars["ARM_TENANT_ID"] = a.TenantID
		vars["ARM_CLIENT_ID"] = a.ClientID
		vars["ARM_CLIENT_SECRET"] = a.ClientSecret
		// ARM_SUBSCRIPTION_ID is absent: the frontend supplies it per request.
	}
	if a := c.GCP; a != nil {
		// Inline JSON wins: it needs no mount, so it cannot break on a file
		// the container cannot see.
		if a.InlineJSON != "" {
			// One line, whatever the form held: the .env format gives a
			// variable a single line, so a pretty-printed key would be split
			// into broken ones. Invalid JSON is left as typed, so the file
			// still shows what the user pasted.
			var buf bytes.Buffer
			if err := json.Compact(&buf, []byte(a.InlineJSON)); err == nil {
				vars["GOOGLE_CREDENTIALS"] = buf.String()
			} else {
				vars["GOOGLE_CREDENTIALS"] = a.InlineJSON
			}
		} else {
			// Empty, never containerPath(""): no key means fall back to
			// Application Default Credentials.
			vars["GOOGLE_APPLICATION_CREDENTIALS"] = ""
			if a.KeyFile != "" {
				vars["GOOGLE_APPLICATION_CREDENTIALS"] = containerPath(cloudGCP, a.KeyFile)
			}
		}
	}
	if a := c.OCI; a != nil {
		vars["OCI_CONFIG_FILE"] = containerPath(cloudOCI, a.ConfigPath)
	}
	if a := c.Kubernetes; a != nil {
		vars["KUBE_CONFIG_PATH"] = containerPath(cloudKube, a.KubeconfigPath)
	}
	return vars
}

// databaseURL embeds the password in the local URL; core-db is the service name.
func databaseURL(password string) string {
	return fmt.Sprintf("postgresql://postgres:%s@core-db:5432/kumoss", password)
}

// dbPassword pulls the password out of a postgres URL, or "" when it has none.
// Split on the LAST @ and the FIRST :, so a : inside the password survives.
func dbPassword(url string) string {
	at := strings.LastIndexByte(url, '@')
	slashes := strings.Index(url, "//")
	if at < 0 || slashes < 0 || at < slashes+2 {
		return ""
	}
	userinfo := url[slashes+2 : at]
	colon := strings.IndexByte(userinfo, ':')
	if colon < 0 {
		return ""
	}
	return userinfo[colon+1:]
}

// writeEnv writes KEY=value lines, sorted so runs are diffable. An empty value
// is written as `KEY=`: the stack reads that differently from a missing key.
// Via writeFile, so a half-finished write cannot truncate the only copy of the
// stack's bearer tokens.
func writeEnv(path string, vars map[string]string) error {
	return writeFile(path, RenderEnvFile(vars), 0o600)
}

// ReadEnv parses KEY=value lines. A malformed line is skipped, not fatal: a
// hand-edited file should not block the run. The exception is a `{`-started
// value that spilled onto lines with no KEY= — a pretty-printed JSON key, as
// older versions wrote. Those lines belong to it, or the key would read back
// truncated and the next write would persist the truncation.
func ReadEnv(path string) map[string]string {
	raw, err := os.ReadFile(path)
	if err != nil {
		return nil
	}
	vars := map[string]string{}
	jsonKey := "" // the key whose JSON value may continue on the next line
	for line := range strings.SplitSeq(string(raw), "\n") {
		line = strings.TrimSpace(line)
		if line == "" || strings.HasPrefix(line, "#") {
			continue
		}
		k, v, ok := strings.Cut(line, "=")
		if !ok {
			if jsonKey != "" {
				vars[jsonKey] += line
			}
			continue
		}
		jsonKey = ""
		k = strings.TrimSpace(k)
		vars[k] = strings.Trim(strings.TrimSpace(v), `"'`)
		if strings.HasPrefix(vars[k], "{") {
			jsonKey = k
		}
	}
	return vars
}

// first returns a if non-empty, else b.
func first(a, b string) string {
	if a != "" {
		return a
	}
	return b
}

// randomHex is 32 bytes of crypto/rand, hex-encoded.
func randomHex() string {
	b := make([]byte, 32)
	if _, err := rand.Read(b); err != nil {
		// Only fails if the OS source is gone; nothing sensible to do but shout.
		panic("render: cannot read randomness: " + err.Error())
	}
	return hex.EncodeToString(b)
}

// WriteObjectStorageEnv writes the bundled RustFS container's own credentials.
//
// Its own file rather than core's: compose hands it to object-storage with
// env_file, and core/.env carries every other secret the storage container has
// no business seeing. The same pair is mirrored into core/.env, because the
// core signs its presigned URLs with them and RustFS must accept the
// signature. Written only when the console is enabled; without it nothing
// reaches the container and both sides keep the built-in default.
func WriteObjectStorageEnv(path string, s *state.State) error {
	return writeFile(path, RenderEnvFile(ObjectStorageEnvVars(s)), 0o600)
}

// ObjectStorageEnvVars is what that file holds, shared so --dry-run previews
// exactly what a real run would write.
func ObjectStorageEnvVars(s *state.State) map[string]string {
	return map[string]string{
		"RUSTFS_ACCESS_KEY": first(s.Secrets.RustFSAccessKey, "rustfsadmin"),
		"RUSTFS_SECRET_KEY": first(s.Secrets.RustFSSecretKey, "rustfsadmin"),
	}
}

// WriteLangfuseEnv writes the key pair langfuse-web provisions its project
// with, in its own file for the same reason as the console's: core/.env
// carries secrets Langfuse has no business seeing. core/.env mirrors the pair,
// because the core signs its traces and prompt reads with it.
func WriteLangfuseEnv(path string, s *state.State) error {
	return writeFile(path, RenderEnvFile(LangfuseEnvVars(s)), 0o600)
}

// LangfuseEnvVars is what that file holds. The INIT names are the ones
// docker-compose.yml interpolates; the core reads the same values unprefixed.
func LangfuseEnvVars(s *state.State) map[string]string {
	return map[string]string{
		"LANGFUSE_INIT_PROJECT_PUBLIC_KEY": s.Secrets.LangfusePublicKey,
		"LANGFUSE_INIT_PROJECT_SECRET_KEY": s.Secrets.LangfuseSecretKey,
	}
}
