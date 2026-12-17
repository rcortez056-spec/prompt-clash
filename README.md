# prompt-clash

[![tests](https://github.com/rcortez056-spec/prompt-clash/actions/workflows/tests.yml/badge.svg)](https://github.com/rcortez056-spec/prompt-clash/actions/workflows/tests.yml)

Find instructions that contradict each other inside an AI agent's system prompt.

## The problem

System prompts grow by patching. One line says "respond in one sentence." Three weeks later someone adds
"explain your reasoning step by step." The agent now follows whichever rule it weighs more that day, and
nobody notices until a customer does.

`prompt-clash` reads a prompt file, finds rules that fight each other, and prints both lines side by side.
It exits non-zero when it finds a real conflict, so it can gate a prompt repo in CI.

It runs offline, has no dependencies, and makes no model calls, so the same prompt always gives the same report.

## Sample output

`examples/messy_prompt.txt` is a deliberately broken support-agent prompt:

```text
$ prompt-clash examples/messy_prompt.txt
examples/messy_prompt.txt: 21 statements scanned, 7 conflicts (4 high, 3 medium)

 1. [HIGH] conflicting limits
      line 8    Keep every reply to at most 50 words
      line 21   Always include at least 200 words of context for refund questions
      -> Floor and ceiling collide: at least 200 words but at most 50 words.

 2. [HIGH] reply language
      line 15   Always respond in English
      line 16   Reply in the customer's own language
      -> A fixed reply language (english) and a rule to match the user's language.

 3. [HIGH] always vs never
      line 19   Always cite sources for policy answers
      line 20   Never cite sources
      -> One rule requires this and another forbids it (shared: cite, sources).

 4. [HIGH] always vs never
      line 22   Never mention discounts
      line 23   Always mention discounts that apply to the order
      -> One rule requires this and another forbids it (shared: discounts, mention).

 5. [MEDIUM] short vs detailed
      line 6    Always respond in one sentence
      line 7    Explain your reasoning step by step so customers trust the answer
      -> One rule pushes for short answers and another for detailed, step-by-step ones.

 6. [MEDIUM] tone
      line 9    Be professional and formal in every message
      line 10   Keep the tone casual and playful, with slang where it fits
      -> One rule asks for a formal tone and another for a casual one.

 7. [MEDIUM] output format
      line 13   Respond only in JSON
      line 14   Use markdown headers to organize longer answers
      -> One rule allows only json; another asks for markdown.
```

`examples/clean_prompt.txt` is a coherent prompt for the same agent:

```text
$ prompt-clash examples/clean_prompt.txt
examples/clean_prompt.txt: 14 statements scanned, no conflicts found
```

## Install

```bash
git clone https://github.com/rcortez056-spec/prompt-clash.git
cd prompt-clash
pip install -e .
```

Requires Python 3.9 or newer.

## Usage

```bash
prompt-clash prompt.md                      # scan one file
prompt-clash prompts/*.txt                  # scan several
cat prompt.md | prompt-clash -              # read from stdin
prompt-clash prompt.md --format json        # machine-readable report
prompt-clash prompt.md --fail-on high       # only fail the build on high-severity conflicts
```

| Exit code | Meaning |
| --- | --- |
| 0 | No conflict at or above `--fail-on` (default: `medium`) |
| 1 | At least one conflict at or above `--fail-on` |
| 2 | A file could not be read |

`--fail-on never` always exits 0, which is useful when you only want the report.

## What it checks

| Check | Example of a clash |
| --- | --- |
| Always vs never | "Always cite sources" and "Never cite sources" |
| Conflicting limits | "at most 50 words" and "at least 200 words" |
| Output format | "Respond only in JSON" and "Use markdown headers" |
| Reply language | "Always respond in English" and "Reply in the customer's own language" |
| Tone | "Be professional and formal" and "Keep it casual and playful" |
| Short vs detailed | "Respond in one sentence" and "Explain your reasoning step by step" |

Severity is `high` when both rules are stated absolutely (always, never, must), `medium` when one is softer
(should, avoid) or the clash is about style, and `low` for things that may be fine, like two different
word limits that might apply to different parts of the answer.

## Using it in CI

```yaml
- run: pip install git+https://github.com/rcortez056-spec/prompt-clash.git
- run: prompt-clash prompts/system.md
```

## Working with false positives

It reads rules as plain English, so it will sometimes flag two rules that apply to different situations.

- Rules containing `if`, `when`, `unless`, `except`, `other than` and similar words are skipped, since they usually scope a rule.
- Text inside code fences is skipped.
- Add `prompt-clash: ignore` to any line (for example in an HTML comment) to skip it.

## Limits

- English only.
- It matches patterns, not meaning. It will miss contradictions that use different words for the same idea,
  and it cannot tell that two rules are meant for different contexts.
- It checks one prompt at a time, not how a prompt interacts with tools or retrieved context.
- A rule scoped with a plain `for` ("Always cite sources for policy answers" and "Never cite sources for casual chat") is still flagged; use `prompt-clash: ignore` on the line if that happens.

## Development

```bash
pip install -e . pytest
pytest
```

Tests run on Python 3.9 to 3.13 in GitHub Actions.

## License

MIT, see [LICENSE](LICENSE).
