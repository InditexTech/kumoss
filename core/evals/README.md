<!--
SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)

SPDX-License-Identifier: Apache-2.0
-->

# Kumoss Evaluation & Benchmarking Harness (`core/evals/`)

An opt-in offline/online evaluation harness for benchmarking prompts, LLM models,
and agent orchestration loops across Kumoss's Tier 1 components and Tier 2
end-to-end Terraform generation workflows, with native Langfuse v4 experiment
tracking over OpenTelemetry (OTLP) and the Langfuse Public REST API.

`core/evals/` is intentionally excluded from `core/Dockerfile` (via `.dockerignore`)
so published images remain unchanged. Live evaluations run inside the `core`
container via an opt-in bind mount so the harness shares `/workspaces` with the
`iac` sidecar and has `git`, `rg`, and `opa` on `PATH`.

---

## Quickstart (Container-Native Execution)

Start the Compose stack first (at minimum `core`, `iac`, and optionally
`langfuse-web` + `langfuse-worker`):

```bash
docker compose up -d
```

### Option A: Zero-Config One-Liner (`docker compose run`)

Run any subcommand ad-hoc without editing `docker-compose.override.yml`:

```bash
docker compose run --rm --no-deps \
  -v "./core/evals:/usr/src/app/evals:ro" \
  core python -m evals doctor
```

### Option B: Persistent Dev Mount (`docker-compose.override.yml`)

Copy the tracked override template once:

```bash
cp docker-compose.override.example.yml docker-compose.override.yml
```

Uncomment the `volumes:` block under `services.core` in `docker-compose.override.yml`
(keeping the `KUMOSS_HOST_CA_DIR` line if you are behind a TLS-inspecting proxy),
recreate `core` with `docker compose up -d core`, and run evaluations directly in
the running container:

```bash
docker compose exec core python -m evals doctor
docker compose exec core python -m evals list
docker compose exec core python -m evals sync-datasets
docker compose exec core python -m evals run --tier tier1 --prompts seed
```

---

## CLI Reference (`python -m evals`)

### `doctor`

Verifies container prerequisites: Python `>= 3.15`, `git`, `rg`, `opa`,
`/workspaces` writability, `iac` sidecar `/v1/health`, Langfuse health + auth,
and configured LiteLLM credentials.

```bash
docker compose exec core python -m evals doctor
```

### `list`

Lists discovered YAML scenarios with optional filters (`--tier`, `--target`,
`--tag`, `--id`):

```bash
docker compose exec core python -m evals list --tier tier1
docker compose exec core python -m evals list --tag aws --tag smoke
```

### `sync-datasets`

Idempotently upserts Git YAML scenarios into Langfuse Datasets
(`kumoss/<tier>/<target>`) using project-unique item IDs
(`<dataset_name>:<scenario_id>`):

```bash
docker compose exec core python -m evals sync-datasets
docker compose exec core python -m evals sync-datasets --tier tier2
```

### `run`

Runs selected scenarios, prints a summary table, optionally writes a JSON report,
and exits non-zero if any scenario fails its gates.

| Flag | Default | Description |
| --- | --- | --- |
| `--tier {tier1,tier2,all}` | `all` | Filter by scenario tier |
| `--target <target>` | *(all)* | Repeatable target filter (`requests_filter`, `prompt_compositor`, `intent_checker`, `drift_reconciliation`, `report_generator`, `generate_validate`, `crud_end_to_end`) |
| `--tag <tag>` | *(all)* | Repeatable tag filter (scenarios must carry every given tag) |
| `--id <id>` | *(all)* | Repeatable exact scenario ID filter |
| `--prompts <spec>` | `seed` | `seed` (disk seeds via in-memory transport) or `langfuse:<label>` (arbitrary Langfuse prompt/policy label) |
| `--langfuse {auto,on,off}` | `auto` | Export unified traces, dataset run items, and scores to Langfuse |
| `--run-name <str>` | auto | Experiment run name (defaults to `eval-<UTC timestamp>-<git sha>`) |
| `--main-model <id>` | config | Override main LiteLLM model ID |
| `--small-model <id>` | config | Override small LiteLLM model ID |
| `--judge-model <id>` | main | Override LLM-as-Judge model ID (always runs at `temperature=0.0`) |
| `--no-judge` | `false` | Skip LLM-as-Judge evaluation even when `judge_criteria` are declared |
| `--terraform-mode {scenario,offline_hcl,iac_validate,iac_plan}` | `scenario` | Override Tier 2 `ITerraform` execution backend |
| `--full-session-llm` | `false` | Run production `STATUS_UPDATE` and `CHAT_REPLY` filler LLM calls |
| `--concurrency <int>` | `2` | Maximum concurrent scenarios |
| `--output-json <path>` | *(none)* | Save full `RunReport` JSON to disk |
| `--keep-workspaces` | `false` | Keep materialized Git workspaces under `/workspaces/_evals/` after completion |

#### Common Examples

```bash
# Offline Tier 1 smoke run against disk seed prompts (no Langfuse required)
docker compose exec core python -m evals run --tier tier1 --tag smoke --prompts seed --langfuse off

# Prompt A/B comparison: disk seeds vs a Langfuse experiment label
docker compose exec core python -m evals run --tier tier1 --prompts seed --run-name baseline-seed
docker compose exec core python -m evals run --tier tier1 --prompts langfuse:exp-v2 --run-name candidate-exp-v2

# Model benchmark on Tier 2 generation + self-repair without cloud credentials
docker compose exec core python -m evals run --tier tier2 --target generate_validate \
  --terraform-mode iac_validate --main-model anthropic/claude-sonnet-4-6 \
  --run-name bench-sonnet-4-6

# Full 8-phase CRUD + OPA compliance end-to-end (uses mock offline AWS provider fixture)
docker compose exec core python -m evals run --tier tier2 --target crud_end_to_end
```

---

## YAML Scenario Schema Reference

Scenarios live under `core/evals/scenarios/{tier1,tier2}/<target>/*.yaml`. Every
YAML file must begin with the repository SPDX header.

```yaml
# SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
#
# SPDX-License-Identifier: Apache-2.0

id: t2-gv-aws-encrypted-s3               # Unique slug (^[a-z0-9][a-z0-9._-]{0,127}$)
name: Generate encrypted AWS S3 bucket
description: Optional human-readable description.
tier: tier2                              # tier1 | tier2
target: generate_validate                # See target list above
tags: [aws, generate_validate, smoke]
query: Create an AWS S3 bucket named orders-ledger-dev with KMS encryption.

context:
  operation: generate                    # generate | drift | import | apply
  providers:
    - provider: aws
      scope_id: null                     # Optional provider scope
  history: []                            # Optional prior turns: [{user, assistant}]
  user_queries: []                       # Optional prior user queries (defaults to [query])
  repo_fixture: aws_minimal              # Directory under core/evals/fixtures/repos/
  branch_files: {}                       # Optional {rel_path: content} committed on eval branch
  session_diff_patch: null               # Optional unified diff applied on eval branch
  plan_text_fixture: null                # File under core/evals/fixtures/plans/
  plan_json_fixture: null                # JSON file under core/evals/fixtures/plans/
  plan_text: null                        # Inline plan text
  plan_json: null                        # Inline plan JSON object
  selected_resources: []                 # Pre-selected resource prompt names
  selected_abbreviations: []             # Pre-selected naming abbreviations
  drift_operations: []                   # Grouped operations for drift_reconciliation
  drift_mode: filter_reconciliation      # split_task | filter_reconciliation | filter_exceptions | reconcile_pipeline
  report_type: generate                  # generate | drift | apply | import
  report_input: null                     # Inline report content
  enable_compliance_checker: null        # Optional per-scenario orchestration override
  block_on_high_impact: null             # Optional per-scenario orchestration override
  max_validation_iteration: null         # Optional per-scenario iteration limit
  terraform_mode: offline_hcl            # offline_hcl | iac_validate | iac_plan

assertions:
  requests_filter:                       # Tier 1: requests_filter
    expected_accepted: true
    expected_explanation_substrings: []
  prompt_compositor:                     # Tier 1: prompt_compositor
    must_include_templates: [s3_bucket]
    must_exclude_templates: [dynamodb]
    must_include_abbreviations: []
    min_recall: 1.0
    min_precision: 0.3
  compliance:                            # Tier 1: intent_checker
    expected_passed: true
    must_flag_rules: []
    must_not_flag_rules: [scope_exceeded]
    expected_sources: []                 # intent | opa
    allow_policy_unavailable: false
  drift_reconciliation:                  # Tier 1: drift_reconciliation
    expected_kept_count: 1
    min_kept_count: null
    max_kept_count: null
    must_keep_substrings: []
    must_remove_substrings: []
    min_excluded_count: null
  report_generator:                      # Tier 1: report_generator
    expected_create: 1
    expected_update: 0
    expected_delete: 0
    expected_recreate: 0
    expected_impact_level: high          # low | medium | high
    expected_drift_status: Succeeded     # Succeeded | Partial | Failed
    min_remediated_resources: null
    min_whitelisted_exceptions: null
    must_mention_exception_substrings: []
  hcl:                                   # Tier 2: HCL AST + regex checks
    must_parse_all_tf: true
    required_resources:
      - type: aws_s3_bucket
        name: app_*                      # Optional fnmatch glob
        attributes:
          bucket: glob:orders-*          # Exact value or glob:<pattern>
    required_variables: []
    required_outputs: []
    required_patterns: []                # Regex patterns across *.tf
    forbidden_patterns: []               # Forbidden regex patterns across *.tf
  plan_diff:                             # Tier 2: plan JSON checks via DeepDiff
    expected_total_changes: null
    forbidden_actions: []
    required_changes: []
    expected_plan_subset: null
  opa:                                   # Real OpaPolicyEngine evaluation on plan_json
    expected_passed: true
    must_flag_rules: []
    must_not_flag_rules: []
  crud:                                  # Tier 2: TerraformCRUDHandler outcome
    expected_blocked: false
    expected_compliance_passed: true
    must_flag_compliance_rules: []
  trajectory:                            # Budget & convergence thresholds
    must_converge: true
    max_validation_iterations: 3
    max_llm_turns: null
    max_tool_calls: null
    max_tool_errors: null
    max_duplicate_tool_calls: 2
    max_nudges: null
    max_total_tokens: null
    max_latency_ms: null
  judge_criteria:                        # Optional LLM-as-Judge rubric (temperature=0.0)
    - id: secure_defaults
      description: Bucket enables SSE-KMS and blocks all public access.
      required: true
```

---

## Evaluator Reference

| Evaluator | Module | Scores Emitted |
| --- | --- | --- |
| `TrajectoryEvaluator` | `evals/evaluators/trajectory.py` | `converged` (BOOL), `validation_iterations`, `llm_turns`, `tool_calls_total`, `tool_errors`, `duplicate_tool_calls`, `nudges_triggered`, `total_tokens`, `latency_ms` (NUMERIC) |
| `Tier1Evaluator` | `evals/evaluators/tier1.py` | Decision, recall/precision, compliance verdict/rules, drift kept/removed counts, report counts/impact/status |
| `HclAstEvaluator` | `evals/evaluators/hcl_ast.py` | `hcl_parse_valid`, `hcl_required_resources`, `hcl_required_variables`, `hcl_required_outputs`, `hcl_required_patterns`, `hcl_no_forbidden_patterns` |
| `PlanDiffEvaluator` | `evals/evaluators/plan_diff.py` | `plan_total_changes`, `plan_no_forbidden_actions`, `plan_required_changes`, `plan_subset_match` |
| `OpaPolicyEvaluator` | `evals/evaluators/opa_eval.py` | `opa_policy_passed`, `opa_expected_rules`, `opa_no_unexpected_rules` |
| `CrudOutcomeEvaluator` | `evals/evaluators/opa_eval.py` | `crud_session_blocked`, `crud_compliance_passed`, `crud_compliance_rules` |
| `LLMJudgeEvaluator` | `evals/evaluators/llm_judge.py` | `judge.<criterion_id>` (BOOL), `judge_pass_rate` (NUMERIC) via `submit_eval_verdict` sentinel tool |

---

## Unit Tests (Offline, Zero LLM Calls)

The harness unit tests live under `core/tests/evals/` and run via `pytest`
without touching any external LLM, database, or Langfuse server:

```bash
cd core
uv run --group tooling pytest tests/evals/ -v
uv run --group tooling basedpyright evals
```

---

## Troubleshooting

- **`iac-sidecar:/v1/health` shows `WARN` in `doctor`:** Ensure the `iac`
  container is running (`docker compose up -d iac`) and `KUMOSS_IAC_TOKEN`
  matches between `core` and `iac`. For fully offline runs without `iac`, pass
  `--terraform-mode offline_hcl`.
- **`iac_validate` / `iac_plan` cannot find workspace directory:** Ensure
  evals run inside the `core` container where `/workspaces` is mounted and
  shared read-write with `iac`. Running on the host falls back to `/tmp/kumoss_evals`,
  which the `iac` container cannot see.
- **`langfuse` shows `WARN` in `doctor`:** Confirm `langfuse-web` is healthy
  and `LANGFUSE_PUBLIC_KEY` / `LANGFUSE_SECRET_KEY` match the project keys, or
  pass `--langfuse off` for local-only runs.
- **Inspecting failed Tier 2 workspaces:** Re-run with `--id <scenario_id> --keep-workspaces`
  to inspect the materialized Git repo under `/workspaces/_evals/<run_name>/<scenario_id>/repo`.
