"""Exact if-chain shapes where the guard answer changed in 0.2.1.

Only chains made of single plain checks (`typeof(v) == "T"`, `typeof(v) ~= "T"`, `not v`,
`v == nil`) are affected; every other shape keeps the earlier answer.
"""

from __future__ import annotations

import textwrap

import pytest

from remoteguard.handlers import find_handlers
from remoteguard.rules import analyze
from remoteguard.tokenizer import tokenize


def rg001(src: str) -> list[int]:
    src = textwrap.dedent(src)
    handlers = find_handlers(tokenize(src), "x.luau")
    assert handlers
    return [
        f.line
        for h in handlers
        for f in analyze(h, src.splitlines())
        if f.rule == "RG001" and "'v'" in f.message
    ]


REPORTED = {
    "else_of_plain_positive": """\
        r.OnServerInvoke = function(player, v)
            if typeof(v) == "number" then
                return 1
            else
                return v + 1
            end
        end
        """,
    "unrelated_elseif_of_plain_positive": """\
        r.OnServerInvoke = function(player, v, w)
            if typeof(v) == "number" then
                return 1
            elseif w then
                return v + 1
            end
        end
        """,
    "else_return_with_kick_only": """\
        r.OnServerInvoke = function(player, v)
            if typeof(v) == "number" then
                print("ok")
            else
                player:Kick("bad")
            end
            return v + 1
        end
        """,
    "chain_without_type_check": """\
        r.OnServerInvoke = function(player, v)
            if not v then
                return
            elseif v == nil then
                return
            end
            return v + 1
        end
        """,
    "chain_inside_unrelated_if": """\
        r.OnServerInvoke = function(player, v)
            if player:GetAttribute("Strict") then
                if not v then
                    return
                elseif typeof(v) ~= "number" then
                    return
                end
            end
            return v + 1
        end
        """,
    "chain_inside_loop": """\
        r.OnServerInvoke = function(player, v)
            for _ = 1, player:GetAttribute("Attempts") do
                if typeof(v) == "number" then
                    print("ok")
                else
                    return
                end
            end
            return v + 1
        end
        """,
    "chain_inside_helper_with_own_parameter": """\
        r.OnServerInvoke = function(player, v)
            local function audit(v)
                if typeof(v) == "number" then
                    print("ok")
                else
                    return
                end
            end
            audit(0)
            return v + 1
        end
        """,
    "reassigned_after_chain": """\
        r.OnServerInvoke = function(player, v)
            if typeof(v) == "number" then
                v = player:GetAttribute("Override")
            else
                return
            end
            return v + 1
        end
        """,
    "conditional_error_on_next_line": """\
        r.OnServerInvoke = function(player, v)
            if typeof(v) == "number" then
                print("ok")
            else
                local strict = player:GetAttribute("Strict") and
                    error("Bad amount")
            end
            return v + 1
        end
        """,
}


CLEAN = {
    "nil_then_type_reject": """\
        r.OnServerInvoke = function(player, v)
            if not v then
                return
            elseif typeof(v) ~= "number" then
                return
            end
            return v + 1
        end
        """,
    "nil_compare_then_type_reject_error": """\
        r.OnServerInvoke = function(player, v)
            if v == nil then
                return
            elseif "number" ~= typeof(v) then
                error("bad amount")
            end
            return v + 1
        end
        """,
    "positive_with_else_return": """\
        r.OnServerInvoke = function(player, v)
            if typeof(v) == "number" then
                print("ok")
            else
                return
            end
            return v + 1
        end
        """,
    "then_of_positive": """\
        r.OnServerInvoke = function(player, v)
            if typeof(v) == "number" then
                return v + 1
            end
        end
        """,
    "elseif_checks_its_own_type": """\
        r.OnServerInvoke = function(player, v)
            if typeof(v) == "number" then
                return v + 1
            elseif typeof(v) == "string" then
                return #v
            end
        end
        """,
    "else_after_rejecting_elseif": """\
        r.OnServerInvoke = function(player, v)
            if typeof(v) == "number" then
                return v + 1
            elseif typeof(v) ~= "string" then
                return
            else
                return v .. "!"
            end
        end
        """,
    "else_of_rejecting_check": """\
        r.OnServerInvoke = function(player, v)
            if typeof(v) ~= "number" then
                return
            else
                return v + 1
            end
        end
        """,
    "logged_in_else": """\
        r.OnServerInvoke = function(player, v)
            if typeof(v) == "number" then
                return v + 1
            else
                warn("Bad amount:", v or "<missing>")
            end
        end
        """,
    "type_read_into_local": """\
        r.OnServerInvoke = function(player, v)
            local kind = typeof(v)
            if typeof(v) == "number" then
                return v + 1
            elseif kind == "string" then
                return #v
            end
        end
        """,
    "chain_then_use_in_nested_block": """\
        r.OnServerInvoke = function(player, v, t)
            if not v then
                return
            elseif typeof(v) ~= "number" then
                error("bad")
            end
            if t then
                return v + 1
            end
        end
        """,
}


@pytest.mark.parametrize("name", sorted(REPORTED))
def test_reported(name):
    assert rg001(REPORTED[name])


@pytest.mark.parametrize("name", sorted(CLEAN))
def test_clean(name):
    assert rg001(CLEAN[name]) == []
