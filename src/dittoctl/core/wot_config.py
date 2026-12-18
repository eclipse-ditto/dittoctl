# Copyright (c) 2026 Contributors to the Eclipse Foundation
#
# See the NOTICE file(s) distributed with this work for additional
# information regarding copyright ownership.
#
# This program and the accompanying materials are made available under the
# terms of the Eclipse Public License 2.0 which is available at
# http://www.eclipse.org/legal/epl-2.0
#
# AI Disclosure: This file was largely AI-generated. The AI-generated
# portions are made available under CC0-1.0 and not subject to the
# project's licence. The human contributor has reviewed and verified
# that the code is correct.
#
# SPDX-License-Identifier: EPL-2.0 AND CC0-1.0
# Assisted-by: Anthropic Claude Opus 5.5 (claude-opus-5-5)
"""Ditto's WoT validation config (Ditto 3.8+), see https://eclipse.dev/ditto/basic-wot-validation-config.html

Three layers make up the config Ditto validates with (the "merged" config): the static config of the
deployment, a global dynamic config (``/devops/wot/config``) and scoped dynamic overrides
(``/devops/wot/config/dynamicConfigs/{scopeId}``) that apply to API calls matching their validation context,
e.g. things with a certain Thing Model. :func:`model_scope` builds such an override for one model, which is how
a model is switched between relaxed and strict validation during a migration.
"""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import quote

from dittoctl.core.client import DittoClient
from dittoctl.errors import DittoctlError

WOT_CONFIG_PATH = "/devops/wot/config"
MERGED_PATH = f"{WOT_CONFIG_PATH}/merged"
SCOPES_PATH = f"{WOT_CONFIG_PATH}/dynamicConfigs"
SCOPE_ID = "scope-id"
# how a relaxed model is validated: "warn" logs violations instead of rejecting the call, "off" skips validation
RELAX_MODES = {
    "warn": {"log-warning-instead-of-failing-api-calls": True},
    "off": {"enabled": False},
}
RELAXED_SCOPE_PREFIX = "relaxed-"
MAX_SCOPE_ID_LENGTH = 200
# regex metacharacters; all non-alphabetic, so a backslash before them is valid in Java's regex syntax too
_REGEX_SPECIAL = re.compile(r"([\\.^$*+?{}\[\]|()])")


def scope_path(scope_id: str) -> str:
    return f"{SCOPES_PATH}/{quote(scope_id, safe='')}"


def get_config(client: DittoClient) -> Any:
    return client.get(WOT_CONFIG_PATH).body


def get_merged(client: DittoClient) -> Any:
    return client.get(MERGED_PATH).body


def put_config(client: DittoClient, config: dict[str, Any]) -> Any:
    return client.put(WOT_CONFIG_PATH, json=config).body


def delete_config(client: DittoClient) -> None:
    client.delete(WOT_CONFIG_PATH)


def list_scopes(client: DittoClient) -> Any:
    return client.get(SCOPES_PATH).body


def get_scope(client: DittoClient, scope_id: str) -> Any:
    return client.get(scope_path(scope_id)).body


def put_scope(client: DittoClient, scope_id: str, section: dict[str, Any]) -> Any:
    """Create or replace a scoped override. Ditto requires the scope id in the body as well; it's added if missing."""
    in_body = section.get(SCOPE_ID)
    if in_body is not None and in_body != scope_id:
        raise DittoctlError(f"the body's {SCOPE_ID} '{in_body}' differs from the scope id '{scope_id}'")
    return client.put(scope_path(scope_id), json={SCOPE_ID: scope_id, **section}).body


def delete_scope(client: DittoClient, scope_id: str) -> None:
    client.delete(scope_path(scope_id))


def exact_pattern(url: str) -> str:
    """A regex matching exactly ``url``, in a syntax that Java (Ditto) and Python read alike."""
    return "^" + _REGEX_SPECIAL.sub(r"\\\1", url) + "$"


def relaxed_scope_id(model_url: str) -> str:
    """The id of the scope that relaxes ``model_url``: stable, so that relaxing again replaces it."""
    slug = re.sub(r"[^A-Za-z0-9._-]+", "-", re.sub(r"^[a-z]+://", "", model_url)).strip("-")
    return (RELAXED_SCOPE_PREFIX + slug)[:MAX_SCOPE_ID_LENGTH]


def model_scope(
    model_url: str, *, mode: str = "warn", feature: bool = False, scope_id: str | None = None
) -> dict[str, Any]:
    """A scoped override relaxing the validation of things (or, with ``feature``, features) with this model."""
    if mode not in RELAX_MODES:
        raise DittoctlError(f"unknown mode '{mode}', expected one of {', '.join(RELAX_MODES)}")
    patterns = "feature-definition-patterns" if feature else "thing-definition-patterns"
    return {
        SCOPE_ID: scope_id or relaxed_scope_id(model_url),
        "validation-context": {patterns: [exact_pattern(model_url)]},
        "config-overrides": dict(RELAX_MODES[mode]),
    }
