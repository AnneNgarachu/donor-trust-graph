# The Donor Trust Graph

**Beyond visibility. Understanding the evidence behind AI recommendations.**

An independent investigation into how AI assistants represent charitable organisations, the accuracy of their recommendations and the evidence that supports their claims. Case study: GiveDirectly. This is Project 001 of *Beyond the Brief*, by Anne Wanjiru Ngarachu.

> This project was not commissioned, requested or endorsed by GiveDirectly or any organisation named in it.

![Project overview](docs/screenshots/overview.png)

## What is here

| | |
|---|---|
| **Research** | [Research brief](docs/research-brief.md) · [How the research developed](docs/research-process.md) · [Methodology](docs/methodology.md) · [Findings](docs/findings.md) · [Limitations](docs/limitations.md) |
| **Engineering** | [Architecture](docs/architecture.md) · [Decisions](docs/decisions.md) |
| **Transparency** | [Use of AI](docs/ai-use.md) |

## Status

This first release publishes research on **the evidence itself**: how five public documents trace to one study, how an author's affiliation is disclosed, how a headline figure differs between versions, and how an evaluator's status changed.

It also publishes **one assessment of AI answers**: three responses from one model (Anthropic claude-sonnet-5) gave an outdated evaluator status as current. This is a small sample and supports no error rate or comparison between providers. Raw responses are not part of this repository, and other assessments are not published.

Content is AI-assisted. "Approved for publication by the author" means the author agreed to release it; it does not mean the author has personally reviewed every raw response or original source. That review is still pending, and hypothesis classifications remain provisional.

## Run it

Requirements: Node.js 22.12 or later, Python 3.13.

```bash
python -m venv .venv
.venv/Scripts/activate          # macOS or Linux: source .venv/bin/activate
pip install -r requirements.txt

pytest                          # research engine and publication boundary

cd web
npm ci
npm run build                   # export curated data, build, check the bundle
npm run preview                 # http://localhost:4321
```

Type check: `npm run typecheck`. Browser and accessibility checks: with the preview running, `node qa/qa.mjs http://localhost:4321` (uses an installed Microsoft Edge).

## The experiment runner

A dry run needs no credentials, makes no network calls and costs nothing:

```bash
PYTHONPATH=src python -m donor_trust_graph.cli --dry-run
```

Live runs call paid APIs, ask for confirmation and are limited by a budget cap. Read each provider's terms on storing and publishing outputs first. Copy `.env.example` to `.env` for credentials, and never commit it.

![Evidence Explorer](docs/screenshots/evidence-explorer.png)

## Licence

No licence is granted yet. All rights reserved by the author. Quotations from published research remain the property of their authors and publishers.
