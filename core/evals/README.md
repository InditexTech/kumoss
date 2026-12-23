<!--
SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)

SPDX-License-Identifier: Apache-2.0
-->

# Kumoss Evaluation and Benchmarking Harness (`core/evals/`)

`core/evals/` is an opt-in evaluation harness for offline and online
benchmarking of prompts, Large Language Models (LLMs), and agent loops. It
tests Tier 1 components and Tier 2 Terraform workflows, and sends experiment
data to Langfuse v4 over OpenTelemetry (OTLP) and the Langfuse
Representational State Transfer (REST) API.

`.dockerignore` excludes `core/evals/` from `core/Dockerfile` so published
images do not change. Mount `core/evals/` into the `core` container to run
live evaluations. Inside `core`, the harness shares `/workspaces` with the
`iac` sidecar and accesses `git`, `rg`, and `opa`.

---

## Quickstart (Container Execution)

Start the Compose stack with `core` and `iac`. Also start `langfuse-web` and
`langfuse-worker` to record runs in Langfuse:

```bash
docker compose up -d --build
```

### Option A: Run a single command (`docker compose run`)

Run any subcommand without editing `docker-compose.override.yml`:

```bash
docker compose run --rm --no-deps \
  -v "./core/evals:/usr/src/app/evals:ro" \
  -v "./core/prompts:/usr/src/app/prompts:ro" \
  core python -m evals doctor
```

### Option B: Add a persistent mount (`docker-compose.override.yml`)

1. Copy the tracked override template:

```bash
cp docker-compose.override.example.yml docker-compose.override.yml
```

> **CAUTION:** If you are behind a TLS-inspecting proxy, keep the
> `KUMOSS_HOST_CA_DIR` line under `volumes:`. Defining `volumes:` replaces the
> list from `*host-ca` and breaks outbound HTTPS trust.

2. Uncomment the `volumes:` block under `services.core` in
   `docker-compose.override.yml` (mounts both `./core/evals` and
   `./core/prompts` so `--prompts seed` reads host edits without rebuilding).
3. Recreate `core` with `docker compose up -d --build core`.
4. Run evaluations inside the container:

```bash
docker compose exec core python -m evals doctor
docker compose exec core python -m evals list
docker compose exec core python -m evals sync-datasets
docker compose exec core python -m evals run --tier tier1 --prompts seed
```

---

## CLI Reference (`python -m evals`)

### `doctor`

This command verifies container prerequisites: Python `>= 3.15`, `git`, `rg`,
`opa`, `/workspaces` write access, the `iac` sidecar `/healthz` endpoint and
bearer token (`iac-sidecar:auth`), Langfuse health and authentication, and
configured LiteLLM credentials.

```bash
docker compose exec core python -m evals doctor
```

### `list`

This command lists discovered YAML scenarios with optional filters (`--tier`,
`--target`, `--tag`, and `--id`):

```bash
docker compose exec core python -m evals list --tier tier1
docker compose exec core python -m evals list --tag aws --tag smoke
```

### `sync-datasets`

This command creates or updates Langfuse Datasets (`kumoss/<tier>/<target>`)
from Git YAML scenarios without duplicating items. Each item uses a
project-unique ID (`<dataset_name>:<scenario_id>`):

```bash
docker compose exec core python -m evals sync-datasets
docker compose exec core python -m evals sync-datasets --tier tier2
```

### `run`

This command runs selected scenarios, prints a summary table, optionally
writes a JSON report, and exits with a non-zero status if any gate fails.

| Flag | Default | Description |
| --- | --- | --- |
| `--tier {tier1,tier2,all}` | `all` | Filter by scenario tier |
| `--target <target>` | *(all)* | Repeatable target filter (`requests_filter`, `prompt_compositor`, `intent_checker`, `drift_reconciliation`, `report_generator`, `generate_validate`, or `crud_end_to_end`) |
| `--tag <tag>` | *(all)* | Repeatable tag filter (scenarios must carry every given tag) |
| `--id <id>` | *(all)* | Repeatable exact scenario ID filter |
| `--prompts <spec>` | `seed` | `seed` (disk seeds in memory) or `langfuse:<label>` (any Langfuse prompt or policy label) |
| `--langfuse {auto,on,off}` | `auto` | Export Langfuse v4 OTel experiments, traces, and scores to Langfuse |
| `--run-name <str>` | auto | Experiment run name (defaults to `eval-<UTC timestamp>-<git sha>`) |
| `--main-model <id>` | config | Override the main LiteLLM model ID |
| `--small-model <id>` | config | Override the small LiteLLM model ID |
| `--judge-model <id>` | main | Override the judge model ID (always runs at `temperature=0.0`) |
| `--no-judge` | `false` | Skip LLM judge evaluation even when a scenario defines `judge_criteria` |
| `--terraform-mode {scenario,offline_hcl,iac_validate,iac_plan}` | `scenario` | Override the Tier 2 `ITerraform` backend |
| `--full-session-llm` | `false` | Run production `STATUS_UPDATE` and `CHAT_REPLY` filler calls |
| `--offline-tools` | `false` | Stub `web_search` and `terraform_docs` deterministically without network or summarizer calls |
| `--concurrency <int>` | `2` | Maximum number of concurrent scenarios |
| `--output-json <path>` | *(none)* | Save the full `RunReport` JSON to disk |
| `--keep-workspaces` | `false` | Keep scenario Git workspaces in `/workspaces/_evals/` after the run |

#### Common Examples

```bash
# Offline Tier 1 smoke run with disk seed prompts (no Langfuse or web search required)
docker compose exec core python -m evals run --tier tier1 --tag smoke --prompts seed --langfuse off --offline-tools

# Prompt A/B comparison: disk seeds against a Langfuse experiment label
docker compose exec core python -m evals run --tier tier1 --prompts seed --run-name baseline-seed
docker compose exec core python -m evals run --tier tier1 --prompts langfuse:exp-v2 --run-name candidate-exp-v2

# Model benchmark on Tier 2 generation and self-repair without cloud credentials
docker compose exec core python -m evals run --tier tier2 --target generate_validate \
  --terraform-mode iac_validate --main-model anthropic/claude-sonnet-4-6 \
  --run-name bench-sonnet-4-6

# Full 8-phase CRUD and OPA compliance end-to-end (uses the mock AWS fixture)
docker compose exec core python -m evals run --tier tier2 --target crud_end_to_end
```

---

## YAML Scenario Schema Reference

Scenarios live in `core/evals/scenarios/{tier1,tier2}/<target>/*.yaml`. Every
YAML file must begin with the repository Software Package Data Exchange (SPDX)
header.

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
    optional_templates: []               # Benign companion templates excluded from precision penalty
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
  hcl:                                   # Tier 2: HCL AST and regex checks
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
  plan_diff:                             # Tier 2: plan JSON checks with DeepDiff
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
  trajectory:                            # Budget and convergence thresholds
    must_converge: true
    max_validation_iterations: 3
    max_llm_turns: null
    max_tool_calls: null
    max_tool_errors: null
    max_duplicate_tool_calls: 2
    max_nudges: null
    max_total_tokens: null
    max_latency_ms: null
  tool_usage:                            # Optional tool discipline, order, and argument checks
    chain: null                          # Optional PromptsLibrary name (for example, IAC_GENERATOR)
    must_call: [read_file]
    must_not_call: [delete_file]
    required_order:
      - [list_dir, read_file]
    max_calls_per_tool: {}
    max_errors_per_tool: {}
    expected_calls:
      - name: read_file
        chain: null
        parameters:
          target_file: main.tf           # Exact, glob:<pat>, or regex:<pat>
        must_succeed: true
    forbidden_calls:
      - name: terraform_docs
        parameters:
          version: "regex:[~><=]"
  judge_criteria:                        # Optional LLM judge rubric (temperature=0.0)
    - id: secure_defaults
      description: Bucket enables SSE-KMS and blocks all public access.
      required: true
```

---

## Evaluator Reference

| Evaluator | Module | Scores Emitted |
| --- | --- | --- |
| `TrajectoryEvaluator` | `evals/evaluators/trajectory.py` | `converged` (BOOL), `validation_iterations`, `llm_turns`, `tool_calls_total`, `tool_errors`, `duplicate_tool_calls`, `nudges_triggered`, `total_tokens`, and `latency_ms` (NUMERIC) |
| `ToolUsageEvaluator` | `evals/evaluators/tool_usage.py` | `tool_usage_required`, `tool_usage_no_forbidden`, `tool_usage_order`, `tool_usage_per_tool_limits`, `tool_usage_expected_calls`, and `tool_usage_forbidden_calls` (BOOL) |
| `Tier1Evaluator` | `evals/evaluators/tier1.py` | Filter decision, template recall and precision, compliance verdict and rules, drift kept and removed counts, report counts, impact level, and drift status |
| `HclAstEvaluator` | `evals/evaluators/hcl_ast.py` | `hcl_parse_valid`, `hcl_required_resources`, `hcl_required_variables`, `hcl_required_outputs`, `hcl_required_patterns`, and `hcl_no_forbidden_patterns` |
| `PlanDiffEvaluator` | `evals/evaluators/plan_diff.py` | `plan_total_changes`, `plan_no_forbidden_actions`, `plan_required_changes`, and `plan_subset_match` |
| `OpaPolicyEvaluator` | `evals/evaluators/opa_eval.py` | `opa_policy_passed`, `opa_expected_rules`, and `opa_no_unexpected_rules` |
| `CrudOutcomeEvaluator` | `evals/evaluators/opa_eval.py` | `crud_session_blocked`, `crud_compliance_passed`, and `crud_compliance_rules` |
| `LLMJudgeEvaluator` | `evals/evaluators/llm_judge.py` | `judge.<criterion_id>` (BOOL) and `judge_pass_rate` (NUMERIC) through `submit_eval_verdict` |

---

## Unit Tests (Offline, Zero LLM Calls)

The harness unit tests live in `core/tests/evals/`. They run with `pytest`
without any external LLM, database, or Langfuse server:

```bash
cd core
uv run --group tooling pytest tests/evals/ -v
uv run --group tooling basedpyright evals
```

---

## Troubleshooting

- **If `iac-sidecar:/healthz` or `iac-sidecar:auth` shows `WARN`:** Start the
  `iac` container (`docker compose up -d iac`) and verify that
  `KUMOSS_IAC_TOKEN` matches in `core` and `iac`. To run without `iac`, pass
  `--terraform-mode offline_hcl`.
- **If `iac_validate` or `iac_plan` cannot find the workspace:** Run
  evaluations inside the `core` container, which shares `/workspaces` with
  `iac`. Host runs write to `/tmp/kumoss_evals`, which the `iac` container
  cannot read.
- **If `langfuse` shows `WARN`:** Verify that `langfuse-web` is healthy and
  that `LANGFUSE_PUBLIC_KEY` and `LANGFUSE_SECRET_KEY` match the project keys.
  For local runs without Langfuse, pass `--langfuse off`.
- **To inspect failed Tier 2 workspaces:** Run the scenario again with
  `--id <scenario_id> --keep-workspaces`. Inspect the Git repository in
  `/workspaces/_evals/<run_name>/<scenario_id>/repo`.
