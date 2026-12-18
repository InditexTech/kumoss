# SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
#
# SPDX-License-Identifier: Apache-2.0

from src.domains.dto import ValidationResultDTO
from src.shared.exceptions import ExceptionHandler


class LLMError(ExceptionHandler):
    """Base exception for the LLM domain."""


class LLMResponseError(ExceptionHandler):
    """Raised when an LLM response is invalid or incomplete after retries."""


class TemplateRendererNotFound(ExceptionHandler):
    """Raised when a prompt template is not found"""


class TemplateRendererArgErr(ExceptionHandler):
    """Raised when a wrong number of arguments have been passed to the renderer function"""


class ToolsDefinitionEmpty(ExceptionHandler):
    """Raised when a list of retrieved tools definitions is empty"""


class HistoryLastTurnError(ExceptionHandler):
    """Raised when trying to fetch the last history Turn from an empty history"""


class HistoryFirstTurnError(ExceptionHandler):
    """Raised when trying to fetch the first history Turn from an empty history"""


class SessionNotInitializeError(ExceptionHandler):
    """Raised when trying to update a non initialized session"""


class SessionNotFound(ExceptionHandler):
    """Raised when a session with a given ID does not exist"""


class ToolExecutionsExceeded(ExceptionHandler):
    """Raised when the chain tool executions has reached the limit"""


class SentinelToolError(ExceptionHandler):
    """Raised when a sentinel tool is not included in the tool list"""


class SentinelToolNotFound(ExceptionHandler):
    """Raised when an inference with multiple tools don't define a sentinel tool"""


class ErrorToolResult(ExceptionHandler):
    """Raised when an tool execution result has failed and the process has to be terminated"""


class ErrorToolServiceNotDefined(ExceptionHandler):
    """Raised when a generation with tools is executed in a class without a tool service instance"""


class UnhandledInferenceFinishReason(ExceptionHandler):
    """Raised when a generation with tools is executed in a class without a tool service instance"""


class SessionConflict(ExceptionHandler):
    """Another call on this session is already in-flight (HTTP 409)."""


class SessionForbidden(ExceptionHandler):
    """Session belongs to a different user_id (HTTP 403)."""


class UserNotFound(ExceptionHandler):
    """Raised when a user with a given ID does not exist (HTTP 404)."""


class UserAlreadyExists(ExceptionHandler):
    """Raised when the (issuer, subject) identity is already provisioned (HTTP 409)."""


class SessionTerminal(ExceptionHandler):
    """Session is completed or abandoned (HTTP 409 with current status)."""


class LastStatusError(ExceptionHandler):
    """Get last status from DB error"""


class ObjectStorageError(ExceptionHandler):
    """Object-storage operation failed for a non-transient reason."""


class ObjectNotFound(ExceptionHandler):
    """Requested object key does not exist in the store (HTTP 404)."""


class ObjectStorageUnavailable(ExceptionHandler):
    """Object store unreachable or timing out (HTTP 503)."""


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


class ManifestReadError(ExceptionHandler):
    """Raised when a root module's manifest exists but cannot be read or parsed."""


class ManifestInputError(ExceptionHandler):
    """Raised when the answers given to configure a manifest are invalid or incomplete."""


class ManifestNotConfigured(ExceptionHandler):
    """Raised when a root module's inputs are requested before its manifest is set up."""


class PolicyEvaluationError(ExceptionHandler):
    """Raised when the compliance policy could not be evaluated: the policy
    could not be fetched, does not compile, timed out, or returned output
    outside the decision contract. Never raised for a policy that ran and
    denied; that is a PolicyDecision with findings."""


class UncompletedSessionException(ExceptionHandler):
    """Used to set the session status as uncompleted"""


class RequestFilterException(UncompletedSessionException):
    """Raised when the request filter service has flagged a query as incorrect"""


class UnfinisedTaskInferenceException(UncompletedSessionException):
    """Raised when the task_complete tool call status is set to false"""
