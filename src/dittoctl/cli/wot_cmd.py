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
"""``dittoctl wot``: Web of Things integration."""

from __future__ import annotations

import sys

import click

from dittoctl.cli import output
from dittoctl.cli.bulk_options import read_json
from dittoctl.cli.options import protected_write
from dittoctl.cli.state import AppState, pass_state
from dittoctl.core import wot_config
from dittoctl.core.things import wot_directory
from dittoctl.errors import AbortedError, DittoError


@click.group("wot")
def wot_group() -> None:
    """Web of Things (WoT): Ditto's Thing Directory. See also 'things td' and 'things migrate-definition'."""


@wot_group.command("directory")
@pass_state
def directory(state: AppState) -> None:
    """Show Ditto's WoT Thing Directory description (/.well-known/wot, Ditto 3.9+)."""
    output.emit(wot_directory(state.client()))


@wot_group.group("config")
def config_group() -> None:
    """Ditto's WoT validation config (Ditto 3.8+; needs the DevOps login, like 'devops').

    Ditto validates with the merged config: the static config of the deployment, the global dynamic config
    ('get', 'put', 'delete') and scoped overrides ('scope ...') for API calls that match them, e.g. things with
    a certain Thing Model. 'relax' and 'strict' switch the validation of one model.

    \b
    Examples:
      dittoctl -c prod-devops wot config merged
      dittoctl -c prod-devops wot config relax https://models.example.org/lamp-2.0.0.tm.jsonld
      dittoctl -c prod-devops wot config strict https://models.example.org/lamp-2.0.0.tm.jsonld
    """


def _confirm(action: str, yes: bool) -> None:
    if yes:
        return
    if not sys.stdin.isatty():
        raise AbortedError(f"refusing to {action} without --yes when not interactive")
    if not click.confirm(f"{action[0].upper()}{action[1:]}?", default=False):
        raise AbortedError("not confirmed")


def _emit_written(body: object, what: str) -> None:
    """Ditto answers some writes with the written config, others with an empty body."""
    if body is None:
        output.info(f"Wrote {what}.")
    else:
        output.emit(body)


yes_option = click.option("-y", "--yes", is_flag=True, help="Don't ask for confirmation.")
data_option = click.option("-d", "--data", "data", required=True, metavar="JSON|@FILE|-", help="The config as JSON.")


@config_group.command("get")
@pass_state
def config_get(state: AppState) -> None:
    """Show the global dynamic config (not the static one: see 'merged')."""
    output.emit(wot_config.get_config(state.client()))


@config_group.command("merged")
@pass_state
def config_merged(state: AppState) -> None:
    """Show the merged config Ditto validates with: static config, global dynamic config and scoped overrides."""
    output.emit(wot_config.get_merged(state.client()))


@config_group.command("put")
@data_option
@protected_write()
@pass_state
def config_put(state: AppState, data: str) -> None:
    """Create or replace the global dynamic config."""
    _emit_written(wot_config.put_config(state.client(), read_json(data)), "the global WoT validation config")


@config_group.command("delete")
@yes_option
@protected_write()
@pass_state
def config_delete(state: AppState, yes: bool) -> None:
    """Delete the global dynamic config: Ditto validates with the static config (and the scoped overrides)."""
    _confirm("delete the global WoT validation config", yes)
    wot_config.delete_config(state.client())
    output.info("Deleted the global WoT validation config.")


@config_group.command("scopes")
@pass_state
def config_scopes(state: AppState) -> None:
    """List the scoped overrides."""
    output.emit(wot_config.list_scopes(state.client()))


@config_group.group("scope")
def scope_group() -> None:
    """A scoped override: config overrides for API calls that match its validation context."""


@scope_group.command("get")
@click.argument("scope_id")
@pass_state
def scope_get(state: AppState, scope_id: str) -> None:
    """Show a scoped override."""
    output.emit(wot_config.get_scope(state.client(), scope_id))


@scope_group.command("put")
@click.argument("scope_id")
@data_option
@protected_write()
@pass_state
def scope_put(state: AppState, scope_id: str, data: str) -> None:
    """Create or replace a scoped override; its body's "scope-id" is filled in if missing.

    \b
    Example: things still on gateway 8.0.0 accept writes matching 9.1.0 (alternative-thing-definitions, in
    Ditto releases after 3.9.11):
      dittoctl wot config scope put gateway-8.0.0 -d @gateway-8.0.0.json
    with gateway-8.0.0.json:
      {"validation-context": {"thing-definition-patterns": ["^https://models.example.org/gateway-8.0.0.tm.jsonld$"]},
       "config-overrides": {"alternative-thing-definitions": ["https://models.example.org/gateway-9.1.0.tm.jsonld"]}}
    """
    _emit_written(
        wot_config.put_scope(state.client(), scope_id, read_json(data)), f"the WoT validation scope '{scope_id}'"
    )


@scope_group.command("delete")
@click.argument("scope_id")
@yes_option
@protected_write()
@pass_state
def scope_delete(state: AppState, scope_id: str, yes: bool) -> None:
    """Delete a scoped override."""
    _confirm(f"delete the WoT validation scope '{scope_id}'", yes)
    wot_config.delete_scope(state.client(), scope_id)
    output.info(f"Deleted the WoT validation scope '{scope_id}'.")


model_argument = click.argument("model_url")
scope_id_option = click.option("--scope-id", help="Id of the scoped override (default: derived from the model URL).")


@config_group.command("relax")
@model_argument
@click.option("--feature", is_flag=True, help="The model is a feature's definition, not the thing's.")
@scope_id_option
@click.option(
    "--mode",
    type=click.Choice(list(wot_config.RELAX_MODES)),
    default="warn",
    show_default=True,
    help="'warn': Ditto logs violations instead of rejecting the API call; 'off': no validation at all.",
)
@protected_write()
@pass_state
def relax(state: AppState, model_url: str, feature: bool, scope_id: str | None, mode: str) -> None:
    """Relax the validation of things (or features) with this Thing Model, for example during a migration.

    Creates a scoped override for exactly this model URL; running it again replaces it. Undo with 'strict'.
    """
    section = wot_config.model_scope(model_url, mode=mode, feature=feature, scope_id=scope_id)
    written = wot_config.put_scope(state.client(), section[wot_config.SCOPE_ID], section)
    if written is not None:
        output.emit(written)
    output.info(
        f"Relaxed ({mode}) the validation of {'features' if feature else 'things'} with {model_url} "
        f"(scope '{section[wot_config.SCOPE_ID]}'); undo with 'wot config strict {model_url}'."
    )


@config_group.command("strict")
@model_argument
@scope_id_option
@protected_write()
@pass_state
def strict(state: AppState, model_url: str, scope_id: str | None) -> None:
    """Validate things (or features) with this Thing Model strictly again: deletes the scope 'relax' created."""
    scope_id = scope_id or wot_config.relaxed_scope_id(model_url)
    try:
        wot_config.delete_scope(state.client(), scope_id)
    except DittoError as e:
        if e.status == 404:
            raise DittoError(
                404,
                e.error,
                f"{model_url} isn't relaxed: there's no scope '{scope_id}'. "
                "'wot config scopes' lists the scoped overrides",
                correlation_id=e.correlation_id,
                body=e.body,
            ) from e
        raise
    output.info(f"Validating {model_url} strictly again (deleted scope '{scope_id}').")
