"""Unit tests for parse_text, inject_source_timestamp, strip_tokens, stamp_completion, remove_completion."""
import pytest
from taskapi.parser import inject_source_timestamp, parse_text, remove_completion, stamp_completion, strip_tokens


# ── §status token ─────────────────────────────────────────────────────────────

def test_parse_status_open():
    assert parse_text("Task §open")["status"] == "open"

def test_parse_status_wait():
    assert parse_text("Task §wait")["status"] == "wait"

def test_parse_status_started():
    assert parse_text("Task §started")["status"] == "started"

def test_parse_status_closed():
    assert parse_text("Task §closed")["status"] == "closed"

def test_parse_status_default_when_absent():
    assert parse_text("Task no status token")["status"] == "open"

def test_parse_status_only_on_first_line():
    result = parse_text("Task\n* §wait is a note")
    assert result["status"] == "open"


# ── > completion token ────────────────────────────────────────────────────────

def test_parse_completed_at_bare_timestamp():
    r = parse_text("Task >:2026-03-30T14:00:00+00:00")
    assert r["completed_at"] == "2026-03-30T14:00:00+00:00"

def test_parse_completed_at_with_actor():
    r = parse_text("Task >pipeline.agent:2026-03-30T14:00:00+00:00")
    assert r["completed_at"] == "2026-03-30T14:00:00+00:00"

def test_parse_completed_at_absent():
    assert parse_text("Task no completion")["completed_at"] is None

def test_parse_completed_at_only_on_first_line():
    r = parse_text("Task\n* >:2026-03-30T14:00:00+00:00 is a note")
    assert r["completed_at"] is None


# ── inject_source_timestamp ───────────────────────────────────────────────────

def test_inject_stamps_existing_source_token():
    """<source token without timestamp gets stamped."""
    result = inject_source_timestamp("Task <cli.ennui2342", "2026-03-31T10:00:00+00:00")
    assert result == "Task <cli.ennui2342:2026-03-31T10:00:00Z"

def test_inject_leaves_already_stamped_token():
    """<source:timestamp already present — leave as-is."""
    text = "Task <cli.ennui2342:2026-03-31T10:00:00Z"
    assert inject_source_timestamp(text, "2026-04-01T00:00:00+00:00") == text

def test_inject_adds_bare_timestamp_when_no_source():
    """No <source token — inject <:timestamp."""
    result = inject_source_timestamp("Task with no source", "2026-03-31T10:00:00+00:00")
    assert result == "Task with no source <:2026-03-31T10:00:00Z"

def test_inject_handles_multi_layer_source():
    """Three-layer provenance string preserved intact."""
    result = inject_source_timestamp("Task <cli.claude-code.ennui2342", "2026-03-31T10:00:00+00:00")
    assert result == "Task <cli.claude-code.ennui2342:2026-03-31T10:00:00Z"


# ── stamp_completion / remove_completion ──────────────────────────────────────

TS = "2026-03-31T10:00:00+00:00"
TSZ = "2026-03-31T10:00:00Z"

def test_stamp_bare_actor_token():
    """Client-supplied >actor (no timestamp) gets stamped."""
    assert f">cli.claude-code.ennui2342:{TSZ}" in stamp_completion("Task >cli.claude-code.ennui2342", TS)

def test_stamp_web_actor_token():
    assert f">web.tm:{TSZ}" in stamp_completion("Task §closed >web.tm", TS)

def test_stamp_fallback_when_no_actor():
    """No >actor token — injects >:timestamp."""
    assert f">:{TSZ}" in stamp_completion("Task §closed", TS)

def test_stamp_preserves_actor_updates_timestamp():
    """Re-closing: actor preserved, timestamp updated."""
    result = stamp_completion("Task §closed >cli.ennui2342:2025-01-01T00:00:00Z", TS)
    assert f">cli.ennui2342:{TSZ}" in result
    assert "2025-01-01" not in result

def test_remove_completion_strips_token():
    assert ">" not in remove_completion("Task §wait >cli.ennui2342:2026-03-31T10:00:00Z")

def test_remove_completion_preserves_annotations():
    result = remove_completion("Task >:2026-03-31T10:00:00Z\n* a note")
    assert ">" not in result.split("\n")[0]
    assert "* a note" in result


# ── strip_tokens ──────────────────────────────────────────────────────────────

def test_strip_tokens_removes_status_token():
    assert strip_tokens("Task §wait") == "Task"

def test_strip_tokens_removes_completion_token():
    assert strip_tokens("Task >:2026-03-30T14:00:00+00:00") == "Task"

def test_strip_tokens_removes_source_with_timestamp():
    assert strip_tokens("Task <rtm.import:2026-03-30T14:00:00+00:00") == "Task"

def test_strip_tokens_removes_status_alongside_other_tokens():
    assert strip_tokens("Buy milk §wait !1 #chores") == "Buy milk"

def test_strip_tokens_leaves_annotation_lines():
    result = strip_tokens("Task §wait\n* a note")
    assert result == "Task"


# ── Tokens only start at word starts (start of line or after whitespace) ─────

@pytest.mark.parametrize("text", [
    "Review and merge isfdb-adapter#13: refresh",
    "Read https://example.com/pull/12#issuecomment-9",
])
def test_mid_word_hash_is_not_a_tag(text):
    assert parse_text(text)["tags"] == "[]"
    assert strip_tokens(text) == text

def test_image_digest_is_not_a_location():
    text = "Update mariadb:11.8.10@sha256:f9c8e149 @desk"
    r = parse_text(text)
    assert r["location"] == "desk"
    assert strip_tokens(text) == "Update mariadb:11.8.10@sha256:f9c8e149"

def test_email_is_not_a_location():
    assert parse_text("Email alice@example.com")["location"] is None

@pytest.mark.parametrize("text", ["Set replicas=2", "Deploy the new ?all=true route"])
def test_mid_word_equals_is_not_a_duration(text):
    assert parse_text(text)["duration"] is None
    assert strip_tokens(text) == text

def test_arrow_is_not_a_completion_token():
    text = "cert-manager auto-upgraded v1.21.0->v1.21.1 §closed"
    assert parse_text(text)["completed_at"] is None
    stamped = stamp_completion(text, "2026-12-11T09:00:00+00:00")
    assert "v1.21.0->v1.21.1 " in stamped
    assert stamped.endswith(" >:2026-12-11T09:00:00Z")
    assert remove_completion(stamped) == text

def test_version_plus_is_not_an_agent():
    text = "Upgrade k3s to v1.32.13+k3s1"
    assert parse_text(text)["assignee_agent"] is None
    assert strip_tokens(text) == text

def test_less_than_mid_word_is_not_provenance():
    text = "Keep x<=5 <cli.claude-code.tm"
    out = inject_source_timestamp(text, "2026-12-11T09:00:00+00:00")
    assert out == "Keep x<=5 <cli.claude-code.tm:2026-12-11T09:00:00Z"

def test_mid_word_priority_and_status_ignored():
    r = parse_text("Say hi!1 and a§b")
    assert r["priority"] is None
    assert r["status"] == "open"

def test_token_at_line_start_still_parses():
    r = parse_text("#home Fix the tap")
    assert r["tags"] == '["home"]'
    assert strip_tokens("#home Fix the tap") == "Fix the tap"

def test_word_start_tokens_still_parse():
    r = parse_text("Call Alice !1 #gtd @desk ^2026-12-12 =30m ++alice +agent.x <src §wait")
    assert r["tags"] == '["gtd"]'
    assert (r["priority"], r["location"], r["duration"]) == (1, "desk", "30m")
    assert (r["assignee_human"], r["assignee_agent"], r["status"]) == ("alice", "agent.x", "wait")
