# SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
#
# SPDX-License-Identifier: Apache-2.0

"""Cloud to Code layout rendering.

The whole scaffold is one ``versions.tf`` per environment folder, and its
content is a pure function of the request: the cloud provider and its
version. No LLM and no sidecar take part: a wrong provider is refused here
before any git call happens.

Files are written and read through ``python-hcl2`` (``hcl2.dumps`` /
``hcl2.loads``), the same library the config inspector uses: the renderer
builds the ``terraform { required_providers {} }`` block as a dict and hcl2
writes it, ``inspect_providers`` parses an existing folder back from the
same shape, so what Kumoss writes is exactly what it can read.
"""

import re

import hcl2
from hcl2.formatter import FormatterOptions
from lark.exceptions import LarkError

from src.shared.exceptions import ExceptionHandler

# The fixed layout: one folder per environment, the folder name is the
# environment name. The create call scaffolds only the one the user chose,
# `dev` by default; the providers call adds any of the others later.
ENVIRONMENTS: tuple[str, ...] = ("dev", "pre", "pro")
DEFAULT_ENVIRONMENT = "dev"

# The file the renderer writes; the import's generated resources go beside
# it in the same folder.
VERSIONS_FILE = "versions.tf"

# Exactly what the IaC sidecar can list a scope of; oci and kubernetes are
# refused because their scopes can never be imported.
CLOUD_PROVIDERS: frozenset[str] = frozenset({"azurerm", "aws", "google"})

# The version written by default for each provider. The user may type any
# other one, and nothing checks it exists: the import's first
# `terraform init` is what refuses an unpublished version.
DEFAULT_VERSIONS: dict[str, str] = {
    "azurerm": "5.16.0",
    "aws": "6.75.0",
    "google": "8.12.0",
}

# The formatter's defaults open empty blocks on two lines; a versions file
# is a handful of lines, so empty blocks collapse to `features {}` on one.
_FORMATTER = FormatterOptions(open_empty_blocks=False)

# The one non-version input: `latest` renders the floating major. Every
# other input is an exact `X.Y.Z`.
LATEST = "latest"
_VERSION = re.compile(r"\d+\.\d+\.\d+")


def _constraint(provider: str, version: str | None, floating: bool) -> str:
    """The version constraint written into ``required_providers``.

    Omitted means the pinned default, ``latest`` the floating major, and
    anything else is written verbatim: ``_validate_version`` has already
    refused whatever is not a version.
    """
    if version in (None, ""):
        if floating:
            return f"~> {DEFAULT_VERSIONS[provider].split('.')[0]}.0"
        return f"= {DEFAULT_VERSIONS[provider]}"
    if version == LATEST:
        return f"~> {DEFAULT_VERSIONS[provider].split('.')[0]}.0"
    return f"= {version}"


def _validate_version(version: str | None) -> None:
    """Refuse anything but omitted, ``latest`` or ``X.Y.Z``."""
    if version in (None, "", LATEST) or _VERSION.fullmatch(version):
        return
    raise ExceptionHandler(
        message=(
            f"Invalid provider version '{version}'. Use 'latest' or an exact "
            "version such as 5.16.0."
        ),
        error_code=422,
    )


def render_provider(
    provider: str, version: str | None = None, floating: bool = False
) -> str:
    """Return the whole content of one environment's ``versions.tf``.

    The file is a single ``terraform { required_providers {} }`` block
    naming ``hashicorp/<provider>``. ``version`` decides the constraint:
    omitted (or ``None``) is the pinned default (``DEFAULT_VERSIONS``),
    ``"latest"`` is the floating major (``~> <major>.0``), and an exact
    ``X.Y.Z`` is pinned as given. Anything else is a 422. The version is
    not checked against the registry: an unpublished one fails at the
    import's first ``terraform init``.

    ``floating`` is the deployment's old override and is kept for callers
    that predate the ``latest`` input: it floats an omitted version too.
    """
    if provider not in CLOUD_PROVIDERS:
        raise ExceptionHandler(
            message=(
                f"Unsupported cloud provider '{provider}'. Supported "
                + f"providers: {', '.join(sorted(CLOUD_PROVIDERS))}."
            ),
            error_code=422,
        )
    _validate_version(version)
    # hcl2 keeps the quotes of values it was given when reading, and writes
    # them back as strings; quoted here so both sides agree. It also strips
    # a leading `=` unless the value is quoted, which _constraint relies on.
    constraint = f'"{_constraint(provider, version, floating)}"'
    content = hcl2.dumps(
        {
            "terraform": [
                {
                    "required_providers": [
                        {
                            provider: {
                                "source": f'"hashicorp/{provider}"',
                                "version": constraint,
                            },
                            "__is_block__": True,
                        }
                    ],
                    "__is_block__": True,
                }
            ]
        },
        formatter_options=_FORMATTER,
    )
    # hcl2's formatter always leaves a trailing comma in object elements;
    # the requested shape has none. Safe because a trailing comma is only
    # ever at a line end, never inside a string value here.
    content = content.replace(",\n", "\n")
    _assert_roundtrip(content, provider, constraint)
    return content


def _assert_roundtrip(content: str, provider: str, constraint: str) -> None:
    # What leaves this function must parse and carry exactly the requested
    # constraint: a malformed versions file would only fail later, in the
    # import's init, with a worse error.
    try:
        parsed = hcl2.loads(content)
    except LarkError as e:
        raise ExceptionHandler(
            message="the rendered versions.tf is not valid Terraform",
            error_code=500,
        ) from e
    required = parsed["terraform"][0]["required_providers"][0]
    body = required.get(provider, {})
    if body.get("source", "").strip('"') != f"hashicorp/{provider}" or body.get(
        "version", ""
    ).strip('"') != constraint.strip('"'):
        raise ExceptionHandler(
            message=f"the rendered versions.tf does not pin '{provider}' as requested",
            error_code=500,
        )


def inspect_providers(existing: dict[str, str]) -> list[dict[str, object]]:
    """Read an environment folder back as a list of provider declarations.

    ``existing`` is keyed by file name inside the folder. Every provider
    entry of every ``terraform { required_providers {} }`` block hcl2 parses
    out of the files is listed once, the first declaration of a provider
    wins, with the constraint its entry pins: ``pinned`` is true for
    ``= X.Y.Z`` and false for a floating constraint (``~> ...``), where
    ``version`` is the constraint without the operator.
    """
    found: dict[str, dict[str, object]] = {}
    for file_name, content in existing.items():
        if not file_name.endswith(".tf"):
            continue
        try:
            parsed = hcl2.loads(content)
        except LarkError:
            # A folder the wizard will offer must be parseable by hcl2;
            # anything else is reported as declaring nothing rather than
            # guessing at partial blocks.
            continue
        for block in parsed.get("terraform", []):
            for required in block.get("required_providers", []):
                for name, body in required.items():
                    # hcl2 keeps the quotes of label strings: '"azurerm"'.
                    name = name.strip('"')
                    if name in found or not isinstance(body, dict):
                        continue
                    constraint = str(body.get("version", "")).strip('"').strip()
                    pinned = constraint.startswith("=")
                    version = constraint.removeprefix("=").lstrip("~> ").strip()
                    found[name] = {
                        "provider": name,
                        "version": version or None,
                        "pinned": pinned,
                    }
    return list(found.values())


def check_bare(existing: dict[str, str]) -> None:
    """Refuse a folder that holds Terraform configuration beyond the scaffold.

    The bare rule is per environment folder, because each call names one
    repository and one environment. Allowed: no ``.tf`` at all, or exactly
    one whose whole content is a ``terraform { required_providers {} }``
    block naming one cloud provider. Comments and any other file (a
    ``README``, a ``.gitignore``) do not count as configuration. A ``409``
    names the offending file, so the user knows the repository is already
    taken and has to use the plain import mode.
    """
    tf_files = sorted(name for name in existing if name.endswith(".tf"))
    if len(tf_files) > 1:
        raise ExceptionHandler(
            message=(
                f"the environment folder already holds Terraform files "
                f"({', '.join(tf_files)}); use the plain import mode instead"
            ),
            error_code=409,
        )
    if not tf_files:
        return
    file_name = tf_files[0]
    try:
        parsed = hcl2.loads(existing[file_name])
    except LarkError as e:
        raise ExceptionHandler(
            message=(
                f"the environment folder already holds Terraform configuration "
                f"({file_name} is not the versions scaffold); use the plain "
                "import mode instead"
            ),
            error_code=409,
        ) from e
    # hcl2 lists comments and block-type flags as `__*__` keys; every other
    # top-level key is a real Terraform block.
    blocks = {key for key in parsed if not key.startswith("__")}
    if blocks != {"terraform"}:
        others = ", ".join(sorted(blocks - {"terraform"}))
        raise ExceptionHandler(
            message=(
                f"the environment folder already holds Terraform configuration "
                f"({file_name} declares {others}); use the plain import mode instead"
            ),
            error_code=409,
        )
    declared = inspect_providers({file_name: existing[file_name]})
    if len(declared) != 1 or declared[0]["provider"] not in CLOUD_PROVIDERS:
        raise ExceptionHandler(
            message=(
                f"the environment folder already holds Terraform configuration "
                f"({file_name} is not the versions scaffold); use the plain "
                "import mode instead"
            ),
            error_code=409,
        )


def plan_versions(
    existing: dict[str, str],
    provider: str,
    version: str | None = None,
    floating: bool = False,
) -> tuple[dict[str, str], list[dict[str, object]]]:
    """What to do with an environment folder that may already hold a provider.

    ``existing`` is keyed by file name inside the folder. When any
    provider is already declared, nothing is written: the folder is
    returned unchanged and every declaration is returned as the current
    value. Otherwise ``versions.tf`` is added with the requested provider
    and the returned list is empty. No add-or-replace choice exists: an
    existing provider is never overwritten.

    ``check_bare`` must run first: it is what refuses a folder that holds
    real configuration, which this function cannot see (it would write
    ``versions.tf`` over an unparseable file or beside a ``main.tf``).
    """
    declared = inspect_providers(existing)
    if declared:
        return dict(existing), declared
    planned = dict(existing)
    planned[VERSIONS_FILE] = render_provider(provider, version, floating)
    return planned, []
