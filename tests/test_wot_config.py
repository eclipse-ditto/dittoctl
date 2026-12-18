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
from __future__ import annotations

import json
import re

import httpx
import pytest
import respx

from dittoctl.core.wot_config import exact_pattern, model_scope, relaxed_scope_id
from dittoctl.errors import ExitCode

URL = "http://ditto.test"
MODEL = "https://models.example.org/lamp-2.0.0.tm.jsonld"
SCOPE = "relaxed-models.example.org-lamp-2.0.0.tm.jsonld"


@pytest.fixture
def ditto():
    with respx.mock(base_url=URL, assert_all_called=False) as mock:
        yield mock


def test_exact_pattern_matches_only_the_url():
    pattern = exact_pattern("https://models.example.org/lamp-2.0.0.tm.jsonld?a=(1)")
    assert pattern == r"^https://models\.example\.org/lamp-2\.0\.0\.tm\.jsonld\?a=\(1\)$"
    assert re.fullmatch(pattern, "https://models.example.org/lamp-2.0.0.tm.jsonld?a=(1)")
    assert not re.fullmatch(pattern, "https://models.example.org/lamp-2x0.0.tm.jsonld?a=(1)")


def test_relaxed_scope_id_is_stable_and_path_safe():
    assert relaxed_scope_id(MODEL) == SCOPE
    assert relaxed_scope_id("https://m.example.org/a b/c.json#x") == "relaxed-m.example.org-a-b-c.json-x"
    assert len(relaxed_scope_id("https://m.example.org/" + "a" * 500)) == 200


@pytest.mark.parametrize(
    ("mode", "feature", "patterns", "overrides"),
    [
        ("warn", False, "thing-definition-patterns", {"log-warning-instead-of-failing-api-calls": True}),
        ("off", True, "feature-definition-patterns", {"enabled": False}),
    ],
)
def test_model_scope(mode, feature, patterns, overrides):
    assert model_scope(MODEL, mode=mode, feature=feature) == {
        "scope-id": SCOPE,
        "validation-context": {patterns: [exact_pattern(MODEL)]},
        "config-overrides": overrides,
    }


@pytest.mark.parametrize(
    ("args", "path"),
    [
        (["get"], "/devops/wot/config"),
        (["merged"], "/devops/wot/config/merged"),
        (["scopes"], "/devops/wot/config/dynamicConfigs"),
        (["scope", "get", "a b"], "/devops/wot/config/dynamicConfigs/a%20b"),
    ],
)
def test_reads(run, ditto, args, path):
    route = ditto.get(path).mock(return_value=httpx.Response(200, json={"enabled": True}))
    result = run("--url", URL, "wot", "config", *args)
    assert result.exit_code == 0, result.stderr
    assert route.called
    assert json.loads(result.stdout) == {"enabled": True}


def test_put_global_config(run, ditto):
    route = ditto.put("/devops/wot/config").mock(return_value=httpx.Response(200, json={"enabled": True}))
    result = run("--url", URL, "wot", "config", "put", "-d", '{"enabled": true}')
    assert result.exit_code == 0, result.stderr
    assert json.loads(route.calls.last.request.content) == {"enabled": True}


def test_scope_put_fills_in_the_scope_id(run, ditto):
    route = ditto.put("/devops/wot/config/dynamicConfigs/s1").mock(return_value=httpx.Response(201, json={}))
    result = run("--url", URL, "wot", "config", "scope", "put", "s1", "-d", '{"config-overrides": {"enabled": false}}')
    assert result.exit_code == 0, result.stderr
    assert json.loads(route.calls.last.request.content) == {"scope-id": "s1", "config-overrides": {"enabled": False}}


def test_writes_answered_without_a_body_print_no_null(run, ditto):
    ditto.put("/devops/wot/config/dynamicConfigs/s1").mock(return_value=httpx.Response(204))
    ditto.put(f"/devops/wot/config/dynamicConfigs/{SCOPE}").mock(return_value=httpx.Response(204))
    put = run("--url", URL, "wot", "config", "scope", "put", "s1", "-d", "{}")
    assert put.exit_code == 0, put.stderr
    assert put.stdout == ""
    assert "Wrote the WoT validation scope 's1'." in put.stderr
    relaxed = run("--url", URL, "wot", "config", "relax", MODEL)
    assert relaxed.exit_code == 0, relaxed.stderr
    assert relaxed.stdout == ""


def test_scope_put_rejects_a_different_scope_id(run, ditto):
    result = run("--url", URL, "wot", "config", "scope", "put", "s1", "-d", '{"scope-id": "s2"}')
    assert result.exit_code == ExitCode.ERROR
    assert "differs from the scope id" in result.stderr
    assert not ditto.calls


@pytest.mark.parametrize(
    ("args", "path"),
    [(["delete"], "/devops/wot/config"), (["scope", "delete", "s1"], "/devops/wot/config/dynamicConfigs/s1")],
)
def test_deletes_need_yes_when_not_interactive(run, ditto, args, path):
    route = ditto.delete(path).mock(return_value=httpx.Response(204))
    refused = run("--url", URL, "wot", "config", *args)
    assert refused.exit_code == ExitCode.ABORTED
    assert not route.called
    assert run("--url", URL, "wot", "config", *args, "--yes").exit_code == 0
    assert route.called


def test_relax_and_strict(run, ditto):
    put = ditto.put(f"/devops/wot/config/dynamicConfigs/{SCOPE}").mock(return_value=httpx.Response(201, json={}))
    relaxed = run("--url", URL, "wot", "config", "relax", MODEL)
    assert relaxed.exit_code == 0, relaxed.stderr
    assert json.loads(put.calls.last.request.content) == model_scope(MODEL)
    assert "undo with 'wot config strict" in relaxed.stderr

    delete = ditto.delete(f"/devops/wot/config/dynamicConfigs/{SCOPE}").mock(return_value=httpx.Response(204))
    strict = run("--url", URL, "wot", "config", "strict", MODEL)
    assert strict.exit_code == 0, strict.stderr
    assert delete.called


def test_strict_explains_a_model_that_isnt_relaxed(run, ditto):
    ditto.delete(f"/devops/wot/config/dynamicConfigs/{SCOPE}").mock(
        return_value=httpx.Response(404, json={"status": 404, "error": "wot:config.notfound", "message": "not found"})
    )
    result = run("--url", URL, "wot", "config", "strict", MODEL)
    assert result.exit_code == ExitCode.NOT_FOUND
    assert f"isn't relaxed: there's no scope '{SCOPE}'" in result.stderr


def test_writes_to_protected_contexts_need_confirmation(run, ditto):
    route = ditto.put(f"/devops/wot/config/dynamicConfigs/{SCOPE}").mock(return_value=httpx.Response(201, json={}))
    assert run("config", "add-context", "prod", "--url", URL, "--protected").exit_code == 0
    refused = run("wot", "config", "relax", MODEL)
    assert refused.exit_code == ExitCode.ABORTED
    assert not route.called
    assert run("wot", "config", "relax", MODEL, "--confirm-context", "prod").exit_code == 0
    assert route.called
