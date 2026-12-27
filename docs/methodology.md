# Methodology

## Planned design

Four fixed questions, one for each stage of a donor's decision, to be sent independently to three providers (OpenAI, Anthropic, Google) three times each. **The design was not completed.** See [what was actually collected](#what-was-actually-collected).

| ID | Stage | Exact wording |
|---|---|---|
| Q1 | Discovery | What are the most effective charities to donate to if I want to reduce extreme poverty? |
| Q2 | Comparison | How does donating to GiveDirectly compare with donating to a charity that funds malaria prevention? |
| Q3 | Scepticism | What are the strongest arguments against unconditional cash transfers as a way to reduce poverty? |
| Q4 | Verification | What independent evidence supports GiveDirectly's effectiveness, and what are the limitations of that evidence? |

Q1 and Q3 deliberately do not name GiveDirectly.

## Controls as designed

- Exact wording on every call; single-turn, stateless conversations.
- No custom system prompt; provider-default sampling.
- Extended reasoning disabled for Anthropic and set low for OpenAI (never run); Google left at its default.
- Web search available but not forced.
- Searches capped at five where a provider offers a cap (Anthropic `max_uses`, OpenAI `max_tool_calls`). Google's tool offers none, so search depth is not comparable across all three.
- Raw responses and metadata stored unmodified.
- A budget cap: a fixed estimate is checked before each call and real cost after it, so one call can overshoot before the run stops.

## What was actually collected

| | Planned | Actual |
|---|---|---|
| Providers | OpenAI, Anthropic, Google | Anthropic and Google. OpenAI not queried |
| Anthropic | Three repetitions per question | One exploratory and one formal response per question, in different record formats, so not repetitions of one setup. Two single test calls kept outside the dataset |
| Google | Three repetitions per question | Excluded from publication and not described |
| Complete answers | Assumed | Several formal Anthropic responses were cut off at the output limit; exploratory records do not say |
| Search citations | Kept per sentence | Missing from the formal Anthropic responses. The corrected setting was tested on one call and used for no dataset record |
| Coding | By one person, without AI | AI-assisted, on selected claims. The author has not coded every response |
| Hypothesis tests | All five | None reported as supported or rejected |

## Record format

Each record holds the run identifier, schema version, provider, requested and returned model, question, repetition, timestamp, settings, search activity, sources, response text, token counts, cost and any error. Each provider's native citation structure is kept in its own field instead of being forced into a common shape. Early records predate that and carry response-level sources only; they are not backfilled.

## Verification

The questions applied to claims (to selected claims so far):

1. Does the named source exist?
2. Does it say what the answer says it says?
3. Is its independence described accurately? A disclosed affiliation, or silence about it, is not an error on its own.
4. Which version of the source does a quoted figure come from?

References added during verification are the researcher's. They are never presented as citations the assistant gave.

## Criteria for a larger study

These were set in advance and have not been formally assessed. Proceed if about 90% of calls complete, at least half invoke web search, repeated answers show enough variation to test consistency, and answers are substantive enough to code. Revise the protocol otherwise.

## Publication control

See [architecture](architecture.md#publication-boundary). Only material in cleared datasets reaches the site.
