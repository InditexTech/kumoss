# SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
#
# SPDX-License-Identifier: Apache-2.0

from src.domains.dto import ValidationResultDTO
from src.shared.exceptions import ExceptionHandler


class LLMError(ExceptionHandler):
    """Base exception for the LLM domain."""

    pass


class LLMResponseError(ExceptionHandler):
    """Raised when an LLM response is invalid or incomplete after retries."""

    pass


class TemplateRendererNotFound(ExceptionHandler):
    """Raised when a prompt template is not found"""

    pass


class TemplateRendererArgErr(ExceptionHandler):
    """Raised when a wrong number of arguments have been passed to the renderer function"""

    pass


class ToolsDefinitionEmpty(ExceptionHandler):
    """Raised when a list of retrieved tools definitions is empty"""

    pass


class HistoryLastTurnError(ExceptionHandler):
    """Raised when trying to fetch the last history Turn from an empty history"""

    pass


class HistoryFirstTurnError(ExceptionHandler):
    """Raised when trying to fetch the first history Turn from an empty history"""

    pass


class SessionNotInitializeError(ExceptionHandler):
    """Raised when trying to update a non initialized session"""

    pass


class SessionNotFound(ExceptionHandler):
    """Raised when a session with a given ID does not exist"""

    pass


class ToolExecutionsExceeded(ExceptionHandler):
    """Raised when the chain tool executions has reached the limit"""

    pass


class SentinelToolError(ExceptionHandler):
    """Raised when a sentinel tool is not included in the tool list"""

    pass


class SentinelToolNotFound(ExceptionHandler):
    """Raised when an inference with multiple tools don't define a sentinel tool"""

    pass


class ErrorToolResult(ExceptionHandler):
    """Raised when an tool execution result has failed and the process has to be terminated"""

    pass


class ErrorToolServiceNotDefined(ExceptionHandler):
    """Raised when a generation with tools is executed in a class without a tool service instance"""

    pass


class UnhandledInferenceFinishReason(ExceptionHandler):
    """Raised when a generation with tools is executed in a class without a tool service instance"""

    pass


class SessionConflict(ExceptionHandler):
    """Another call on this session is already in-flight (HTTP 409)."""

    pass


class SessionForbidden(ExceptionHandler):
    """Session belongs to a different user_id (HTTP 403)."""

    pass


class UserNotFound(ExceptionHandler):
    """Raised when a user with a given ID does not exist (HTTP 404)."""

    pass


class UserAlreadyExists(ExceptionHandler):
    """Raised when the (issuer, subject) identity is already provisioned (HTTP 409)."""

    pass


class SessionTerminal(ExceptionHandler):
    """Session is completed or abandoned (HTTP 409 with current status)."""

    pass


class LastStatusError(ExceptionHandler):
    """Get last status from DB error"""

    pass


class ObjectStorageError(ExceptionHandler):
    """Object-storage operation failed for a non-transient reason."""

    pass


class ObjectNotFound(ExceptionHandler):
    """Requested object key does not exist in the store (HTTP 404)."""

    pass


class ObjectStorageUnavailable(ExceptionHandler):
    """Object store unreachable or timing out (HTTP 503)."""

    pass


class ValidationLoopExceededError(ExceptionHandler):
    """Raised when the validation loop has exceeded the retries.

    ``result`` is the last attempt's, for callers that can still use a
    partial outcome.
    """

    def __init__(
        self,
        message: str,
        error_code: int,
        result: ValidationResultDTO | None = None,
    ):
        super().__init__(message, error_code)
        self.result: ValidationResultDTO | None = result


class GenerationDeclinedError(ExceptionHandler):
    """Raised when a generation round leaves nothing to validate.

    The IaC generator declined the request (``task_complete`` with
    ``status: false`` and no file edited), or the session branch holds no
    change to plan. ``message`` is the reason given to the user.
    """

    pass


class ManifestReadError(ExceptionHandler):
    """Raised when a root module's manifest exists but cannot be read or parsed."""

    pass


class ManifestInputError(ExceptionHandler):
    """Raised when the answers given to configure a manifest are invalid or incomplete."""

    pass


class ManifestNotConfigured(ExceptionHandler):
    """Raised when a root module's inputs are requested before its manifest is set up."""

    pass


class PolicyEvaluationError(ExceptionHandler):
    """Raised when the compliance policy could not be evaluated: the policy
    could not be fetched, does not compile, timed out, or returned output
    outside the decision contract. Never raised for a policy that ran and
    denied; that is a PolicyDecision with findings."""

    pass
