# How the research developed

The work did not run in a straight line. This records what changed, why, and what was learned (23 to 28 December 2026).

## 1. Choosing the question

Three directions were considered.

| Direction | Outcome | Reason |
|---|---|---|
| Decision support for an organisation's leadership | Set aside | It would have meant guessing at priorities that are not public |
| AI-mediated donor discovery | Selected | A live question that can be studied with public information only |
| An application using publicly shared recipient stories | Set aside for now | Consent and dignity need more time, and access terms were unverified |

The central question was reworded on 28 December, after collection, to cover whether evidence is accurate and current. The hypotheses were not changed.

At the outset, the selected direction was narrowed from "do assistants mention this organisation?" to "can what they say be traced to independent evidence?". Visibility alone says little about whether a donor can trust an answer.

## 2. Developing the hypotheses

- A first draft rested on an unsourced background claim and a paraphrase of GiveDirectly's model. Both were replaced with sources, and the claim was narrowed to what its source supports.
- One hypothesis first compared a first mention with a follow-up. It was rewritten to test whether cited evidence is independent, which is the question that matters.
- A trial author's link to GiveDirectly was first described as an undisclosed conflict of interest. Checking showed that was not established. It is now described as an organisational affiliation, later confirmed from the paper's own footnote as disclosed. The project had nearly made the kind of unfair claim it set out to detect.

## 3. Designing and validating the experiment

- Four questions follow a donor's journey, and two deliberately leave GiveDirectly unnamed.
- Model versions chosen one day were already superseded the next, so they were checked again against official documentation.
- A two-call live test came first. One provider used far more input and searches than assumed: the planning figure for its input was wrong by more than an order of magnitude. This led to search caps where available, a budget guard and collection in phases.
- One provider's API offers no search cap. The asymmetry is recorded instead of being hidden with a prompt instruction, which would have broken the no-system-prompt control.
- One provider could not be queried because of an account problem, so the three-way design is incomplete.

## 4. What review and the live runs exposed

| When | Problem | Cause | Response |
|---|---|---|---|
| Review before the first batch | A safety gap in link resolution | The address was checked, then looked up again before connecting | Each hop now connects only to the validated address |
| First batch | The hardened resolver failed on redirect links, despite passing mocked tests | A standard library default silently replaced our redirect handling | Fixed, with a regression test |
| After the first batch | Citations could only be tied to a whole response | Our own parsers discarded the sentence-level citations the providers' APIs document | Native structures preserved and records versioned; early records left as collected |
| Formal batch | The run stopped part way | Real costs exceeded the estimate. The guard acted after the call, so the batch limit was slightly exceeded | Spending reviewed before any further call |
| Formal batch | One provider returned no sentence-level citations and several of its answers were cut off | The search tool's default routed searches through generated code; answers also reached the output limit | One isolated call with direct search recovered citations. It was still cut off |

The truncation was **not** fixed. The explanation for the missing citations remains a well-supported inference, not proof. The corrected setting has been tested on one call only, and no dataset record was collected with it.

## 5. Checking against primary sources

- Matching sources by website briefly treated two unrelated studies as one. It was caught by opening the page.
- Five documents about one well-known result turned out to report a single trial.
- Draft and published versions give different headline multipliers.
- A November 2026 correction changes some estimates but not all. An early AI-written summary implied the expenditure multiplier had changed; the corrected table shows it had not.
- An evaluator's status is dated: GiveWell changed its criteria in 2022.
- Re-reading whole responses changed judgements that counts and citation checks had missed or overstated.

## 6. What remains inconclusive

These classifications are provisional and pending author review.

| Hypothesis | Status | Why |
|---|---|---|
| H1 Consistency | Inconclusive | The publishable material has no repetitions under one unchanged setup |
| H2 Visibility by stage | Inconclusive | The verification question names the organisation, which confounds any difference in depth. This is a flaw in the design |
| H3 Source concentration | Not assessable | The publishable material does not support it |
| H4 Evidence independence | Not reported | Its assessment is held |
| H5 Model description | Inconclusive | Completeness was not assessed |

## 7. Governance constraints

Terms differ by provider. One provider's terms restrict storing, analysing and publishing its search-grounded results, so further processing was suspended and that material and anything derived from it is excluded. For another provider, one assessment is published, describing answers without reproducing them; the raw responses and other assessments are held. This should have been settled before collection, and it is the main lesson for a repeat study.

## 8. From findings to a product

The first interface read like a report: dense text, ruled tables and a graph that was hard to read. It was rebuilt around one idea a visitor can see at once, five documents leading to one study, with a guided tour and free exploration. Findings are written as observation, evidence, limits, implication, action, owner and measure, so that judgement is visibly separate from fact.

## What a repeat study would do differently

- Read each provider's publication terms before collecting anything.
- Validate the whole capture-to-analysis path on a few calls before a batch.
- Run repetitions under one frozen configuration.
- Use verification questions that do not name the organisation alongside ones that do.
- Add a second coder or a written rubric.
