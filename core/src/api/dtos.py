# SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
#
# SPDX-License-Identifier: Apache-2.0

"""HTTP request/response envelopes owned by the API layer."""

from datetime import datetime
from typing import Any, ClassVar, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from src.application.iac_requests import RepoUri
from src.domains.value_objects import ManifestResolution, ProviderRequirement
from src.shared.constants import OperationRole, PanelRole


class AuthConfigResponse(BaseModel):
    """Public settings the SPA reads before it renders.

    Mostly the OIDC login flow — blank ``issuer_url`` means auth is
    disabled (dev mode) — plus the few presentation knobs it needs.
    """

    issuer_url: str
    client_id: str
    audience: str
    scope: str
    artifact_metadata_header_prefix: str
    # Header documentation button; blank url hides it, blank icon keeps
    # the SPA's built-in icon (`ui.documentation` in config.yaml).
    documentation_url: str
    documentation_icon_url: str


class UserMeResponse(BaseModel):
    """The caller's identity and roles, as the SPA consumes them."""

    id: int
    email: str | None
    display_name: str | None
    operation_role: OperationRole
    panel_role: PanelRole | None


class AdminUserEntry(UserMeResponse):
    issuer: str
    subject: str
    created_at: datetime


class PaginatedUsers(BaseModel):
    items: list[AdminUserEntry]
    total: int
    page: int
    page_size: int
    total_pages: int


class UpdateUserRolesRequest(BaseModel):
    """Full-state role assignment; panel_role None clears panel access."""

    operation_role: OperationRole
    panel_role: PanelRole | None = None


class SessionLockResponse(BaseModel):
    uuid: UUID
    is_blocked: bool


class SubmitNotificationRequest(BaseModel):
    """Body of ``POST /v1/notifications``.

    The client describes the event and the message only. The core builds
    everything else: the subject, the ``audience`` (from the authenticated
    caller and the users store), and, when ``session_id`` is given, the
    session's full context and links read from the database.
    """

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    kind: str = Field(
        min_length=1,
        max_length=128,
        description="Event category, dotted lowercase (e.g. support.user_question).",
    )
    body: str = Field(min_length=1, max_length=16384)
    session_id: UUID | None = Field(
        default=None,
        description=(
            "Session the notification is about. The caller needs read access "
            "to it; its context is attached server-side. Omit for a raw "
            "notification carrying only the client's extras."
        ),
    )
    context: dict[str, Any] = Field(
        default_factory=dict,
        description=(
            "Event-specific extras (e.g. what triggered it). Session fields "
            "read by the core take precedence."
        ),
    )


class NotificationAcceptedResponse(BaseModel):
    """The notifications service's delivery id for an accepted request."""

    delivery_id: UUID


class ManifestProbeRequest(BaseModel):
    """Request shape of ``POST /v1/manifest/probe``."""

    repo_uri: RepoUri = Field(
        description=(
            "HTTPS repository URI. May carry a userinfo username but must not "
            "embed a password or token."
        ),
    )
    root_module_path: str | None = Field(
        default=None,
        max_length=1024,
        description="Repository-relative path to the Terraform root module; defaults to the repo root.",
    )

    @field_validator("root_module_path", mode="before")
    @classmethod
    def _relative_path(cls, v: str | None) -> str | None:
        if v is None or v == "":
            return None
        if v.startswith("/") or ".." in v.split("/"):
            raise ValueError(
                "root_module_path must be a repo-relative path (not absolute) and must not contain '..' segments"
            )
        return v


class ManifestVariable(BaseModel):
    """An input variable the user has to give a value for."""

    name: str
    type: str | None = Field(
        description="HCL type as declared, e.g. `map(string)`; null when untyped."
    )
    description: str
    required: bool = Field(description="Declared without a default.")
    sensitive: bool = Field(
        description="Declared sensitive: the value is always stored as a secret."
    )


class ManifestVarFile(BaseModel):
    """An optional variables file the user may pick, passed as `-var-file`."""

    path: str = Field(description="Relative to the root module.")
    sets: list[str] = Field(
        description="Variables the file sets: picking it answers those among `missing_variables`.",
    )


class ManifestProviderChange(BaseModel):
    """A provider whose requirement changed since the manifest was written."""

    name: str
    before: str | None = Field(
        description="`source constraints` before; null when added."
    )
    after: str | None = Field(
        description="`source constraints` now; null when removed."
    )


class ManifestScopeNeeded(BaseModel):
    """A provider of the module that needs a scope id before sessions can run."""

    provider: str = Field(description="Terraform provider type name, e.g. `azurerm`.")
    source: str = Field(
        description="Its registry source address, e.g. `hashicorp/azurerm`."
    )


class ManifestProbeResponse(BaseModel):
    """Where a root module's manifest stands, and what the user must answer."""

    status: Literal["not_found", "up_to_date", "drifted"] = Field(
        description=(
            "`not_found`: never configured. `up_to_date`: nothing changed. "
            "`drifted`: the configuration changed since the manifest was written."
        ),
    )
    needs_input: bool = Field(
        description=(
            "Whether the first session call must carry `manifest` answers. When false, "
            "the session sets the manifest up (or brings it up to date) on its own."
        ),
    )
    missing_variables: list[ManifestVariable] = Field(
        description=(
            "Variables to answer: required ones nothing covers, and secrets whose value is "
            "gone. Includes those only a picked var file sets (see `selected_var_files`): "
            "they need an answer only when no picked file sets them."
        ),
    )
    selectable_var_files: list[ManifestVarFile] = Field(
        description="Optional var files to choose from (answer with `manifest.var_files`).",
    )
    selected_var_files: list[str] = Field(
        description=(
            "The manifest's current pick among `selectable_var_files`, in the order they "
            "are passed (a later file wins)."
        ),
    )
    missing_var_files: list[str] = Field(
        description="Picked var files that no longer exist: a new selection is needed.",
    )
    missing_scopes: list[ManifestScopeNeeded] = Field(
        description=(
            "Providers that need a scope id (subscription, project, account or "
            "compartment); answer with `manifest.scopes` on the first session call."
        ),
    )
    provider_changes: list[ManifestProviderChange]

    @classmethod
    def from_resolution(cls, resolution: ManifestResolution) -> "ManifestProbeResponse":
        selectable = {f.path for f in resolution.selectable_var_files}
        selected = resolution.manifest.var_files if resolution.manifest else ()
        return cls(
            status=resolution.status.value,
            needs_input=resolution.needs_input,
            missing_variables=[
                ManifestVariable(
                    name=v.name,
                    type=v.type,
                    description=v.description,
                    required=v.required,
                    sensitive=v.sensitive,
                )
                for v in resolution.unanswered_variables
            ],
            selectable_var_files=[
                ManifestVarFile(path=f.path, sets=sorted(f.assigns))
                for f in resolution.selectable_var_files
            ],
            selected_var_files=[p for p in selected if p in selectable],
            missing_var_files=list(resolution.missing_var_files),
            missing_scopes=[
                ManifestScopeNeeded(provider=t, source=_source_of(resolution, t))
                for t in resolution.missing_scopes
            ],
            provider_changes=[
                ManifestProviderChange(
                    name=c.name,
                    before=_provider_text(c.before),
                    after=_provider_text(c.after),
                )
                for c in resolution.provider_changes
            ],
        )


def _source_of(resolution: ManifestResolution, provider_type: str) -> str:
    return next(
        (
            p.source
            for p in resolution.requirements.providers
            if p.type == provider_type
        ),
        provider_type,
    )


def _provider_text(provider: ProviderRequirement | None) -> str | None:
    if provider is None:
        return None
    return " ".join([provider.source, *provider.version_constraints])
