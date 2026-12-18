# SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
#
# SPDX-License-Identifier: Apache-2.0

from src.shared.exceptions import ExceptionHandler


class ToolDefinitionContextNotFound(ExceptionHandler):
    """Raised when a tool definition is not found given a Context"""


class ToolDefinitionNameNotFound(ExceptionHandler):
    """Raised when a tool definition is not found given a Tool name"""


class InferenceCallThinkingToolError(ExceptionHandler):
    """Raised when an inference is invoked with tools and thinking enabled"""


class InferenceCallAPIError(ExceptionHandler):
    """Raised when all attemps have been exhausted"""


class PromptFetchError(ExceptionHandler):
    """Raised if a prompt could not be fetched from Langfuse"""


class PromptSeedLoadError(ExceptionHandler):
    """Raised when a seed YAML file is malformed or fails schema validation"""


class PromptSeedPushError(ExceptionHandler):
    """Raised when seeding prompts into Langfuse fails (after connect retries)"""


class TracerProviderError(ExceptionHandler):
    """Raised if a tracer provider could not be initialized"""


class TracerRootContextError(ExceptionHandler):
    """Raised when a child Span didn't find parent span context"""


class RipgrepError(ExceptionHandler):
    """Raised when an error is found when executing the ripgrep command"""


class ToolInferenceParamsError(ExceptionHandler):
    """Raised when an inference tool call doesn't return the expected structure"""


class TerraformResourceNotFoundException(ExceptionHandler):
    """Raised when a Terraform resource is not found given an ID"""


class WebSearchToolNoContent(ExceptionHandler):
    """Raised when a web search doesn't return any content"""


class SearchEngineError(ExceptionHandler):
    """Raised when the configured search engine call fails"""


class TerraformRegistryError(ExceptionHandler):
    """Raised when the Terraform Registry cannot be reached or answers badly"""


class TerraformDocsNotFoundError(ExceptionHandler):
    """Raised when the registry has no documentation for a provider, version or type"""


class PageReadError(ExceptionHandler):
    """Raised when a page could not be read or parsed"""


class PageSummaryError(ExceptionHandler):
    """Raised when the summary inference for one search page fails"""


class PageSelectionError(ExceptionHandler):
    """Raised when the cross-page selection inference fails"""


class CloudLoginError(ExceptionHandler):
    """Raised when an error occurs during cloud login"""


class CliError(ExceptionHandler):
    """Raised when an error occurs during CLI command execution"""


class CliTimeoutError(ExceptionHandler):
    """Raised when a CLI command times out"""


class RepositoryUnreachable(ExceptionHandler):
    """Raised when git cannot reach or read a remote; git's output is only logged."""

    def __init__(self, error_code: int):
        super().__init__(
            message="Repository is not reachable or access was denied.",
            error_code=error_code,
        )


class InvalidRootModulePath(ExceptionHandler):
    """Raised when the root module does not resolve to a directory inside the clone."""


class TokenValidationError(ExceptionHandler):
    """Raised when a bearer token fails OIDC validation (HTTP 401)."""


class TerraformBackendError(ExceptionHandler):
    """Raised when Terraform backend override found an error."""


class CustomFileNotFoundError(ExceptionHandler):
    """FileNotFoundError custom exception"""


class SearchReplaceBlockError(ExceptionHandler):
    """Raised when replace_in_file receives malformed or non-applicable SEARCH/REPLACE blocks"""


class ConfigInspectionError(ExceptionHandler):
    """Raised when terraform-config-inspect fails or reports configuration errors."""
