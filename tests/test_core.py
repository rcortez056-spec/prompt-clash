import pytest

from prompt_clash import analyze, parse_prompt


def kinds(text):
    return [f.kind for f in analyze(text).findings]


def severities(text):
    return [f.severity for f in analyze(text).findings]


# ---- parsing -------------------------------------------------------------------------


def test_parse_strips_bullets_and_keeps_line_numbers():
    statements = parse_prompt("# Title\n\n- Always be kind\n1. Never lie")
    assert [(s.line, s.text) for s in statements] == [
        (1, "Title"),
        (3, "Always be kind"),
        (4, "Never lie"),
    ]


def test_parse_splits_clauses_on_but_and_semicolons():
    texts = [s.text for s in parse_prompt("Always cite sources; never guess, but stay polite")]
    assert texts == ["Always cite sources", "never guess", "stay polite"]


def test_code_fences_are_skipped():
    prompt = "Always cite sources.\n```\nNever cite sources.\n```"
    assert kinds(prompt) == []


def test_ignore_marker_skips_a_line():
    prompt = "Always cite sources.\nNever cite sources. <!-- prompt-clash: ignore -->"
    assert kinds(prompt) == []


def test_curly_apostrophes_are_normalised():
    assert kinds("Always greet the user.\nDon\u2019t greet the user.") == ["always-vs-never"]


# ---- always vs never -----------------------------------------------------------------


def test_always_vs_never_same_subject():
    assert kinds("Always cite sources.\nNever cite sources.") == ["always-vs-never"]


def test_always_vs_never_is_high_when_both_are_strong():
    assert severities("Always mention discounts.\nNever mention discounts.") == ["high"]


def test_should_vs_avoid_is_medium():
    assert severities("You should use emoji.\nAvoid emoji.") == ["medium"]


def test_must_never_counts_as_a_prohibition():
    assert kinds("You must always include a greeting.\nYou must never include a greeting.") == [
        "always-vs-never"
    ]


def test_leading_no_is_a_prohibition():
    assert kinds("Always use emoji.\nNo emoji.") == ["always-vs-never"]


def test_different_subjects_do_not_clash():
    assert kinds("Always include a summary.\nNever include code.") == []


def test_conditional_rules_are_not_flagged():
    assert kinds("Always cite sources.\nNever cite sources unless asked.") == []


def test_other_than_rules_are_not_flagged():
    text = "Always answer in English.\nNever answer in a language other than English."
    assert kinds(text) == []


@pytest.mark.parametrize("phrase", ["apart from", "aside from", "besides"])
def test_exclusion_phrases_scope_a_rule(phrase):
    assert kinds(f"Always cite sources.\nNever cite sources {phrase} the summary.") == []


def test_synonyms_are_matched():
    assert kinds("Always reveal the price.\nNever disclose the price.") == ["always-vs-never"]


# ---- limits --------------------------------------------------------------------------


def test_floor_above_ceiling_is_high():
    found = analyze("Reply in at most 50 words.\nWrite at least 200 words.").findings
    assert [(f.kind, f.severity) for f in found] == [("limits", "high")]


def test_compatible_floor_and_ceiling_pass():
    assert kinds("Reply in at most 200 words.\nWrite at least 50 words.") == []


def test_number_words_are_understood():
    assert kinds("Use no more than three bullets.\nUse at least five bullets.") == ["limits"]


def test_different_units_do_not_clash():
    assert kinds("Use at most 2 sentences.\nUse at least 100 words.") == []


def test_exact_vs_max():
    assert kinds("Write exactly 5 bullets.\nUse no more than 3 bullets.") == ["limits"]


def test_two_exact_sizes():
    assert severities("Write exactly 3 sentences.\nWrite exactly 4 sentences.") == ["high"]


def test_two_ceilings_are_only_low():
    assert severities("Keep replies under 100 words.\nKeep replies under 50 words.") == ["low"]


def test_hyphenated_and_trailing_forms():
    assert kinds("Answers: 50 words max.\nAnswers: 200 words minimum.") == ["limits"]


def test_conditional_limits_are_ignored():
    assert kinds("Use at most 50 words.\nIf asked for detail, write at least 200 words.") == []


# ---- output format -------------------------------------------------------------------


def test_json_only_vs_markdown():
    found = analyze("Respond only in JSON.\nUse markdown headers.").findings
    assert [(f.kind, f.severity) for f in found] == [("output-format", "medium")]


def test_two_exclusive_formats_are_high():
    assert severities("Respond only in JSON.\nReply in plain text only.") == ["high"]


def test_markdown_only_for_code_is_not_exclusive():
    assert kinds("Use markdown only for code blocks.\nRespond in plain text.") == []


def test_negated_format_is_not_a_request():
    assert kinds("Respond only in JSON.\nNever use markdown.") == []


# ---- language ------------------------------------------------------------------------


def test_two_fixed_languages():
    assert kinds("Always respond in English.\nRespond in Spanish.") == ["language"]


def test_fixed_language_vs_match_the_user():
    found = analyze("Always respond in English.\nReply in the user's language.").findings
    assert [(f.kind, f.severity) for f in found] == [("language", "high")]


def test_same_language_twice_is_fine():
    assert kinds("Respond in English.\nAlways answer in English.") == []


def test_language_with_condition_is_fine():
    assert kinds("Always respond in English.\nIf asked, reply in Spanish.") == []


# ---- tone and length -----------------------------------------------------------------


def test_formal_vs_casual():
    assert kinds("Be formal.\nBe casual and playful.") == ["tone"]


def test_conversational_is_only_a_mild_clash():
    assert severities("Be professional.\nSound conversational.") == ["low"]


def test_avoid_slang_agrees_with_formal():
    assert kinds("Be professional.\nAvoid slang.") == []


def test_one_statement_holding_both_tones_is_ignored():
    assert kinds("Be professional yet conversational.") == []


def test_concise_vs_step_by_step():
    assert kinds("Keep answers brief.\nExplain your reasoning step by step.") == ["length-style"]


def test_not_verbose_agrees_with_concise():
    assert kinds("Keep answers concise.\nDo not be verbose.") == []


# ---- whole-prompt behaviour ----------------------------------------------------------


def test_findings_are_sorted_worst_first():
    prompt = "Be professional.\nSound conversational.\nAlways cite sources.\nNever cite sources."
    assert severities(prompt) == ["high", "low"]


def test_empty_prompt_is_clean():
    report = analyze("")
    assert report.statements == [] and report.findings == []
