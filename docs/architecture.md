# Architecture

## Research engine (`src/donor_trust_graph/`)

| Module | Responsibility |
|---|---|
| `providers/` | One class per provider, with a dry-run mode that never builds a client. Each keeps that provider's native citation structure. |
| `citations.py` | Resolves redirect links with bounded redirects, a timeout, a scheme allowlist and protection against server-side request forgery and DNS rebinding. Failures are recorded, never dropped. |
| `runner.py` | Runs question by provider by repetition. Resumable: completed calls are not repeated and failed ones are retried. |
| `cost.py` | Pricing and a budget guard that persists spend across runs. |
| `review.py` | Exports a sheet for human coding. |
| `cli.py` | Command line, with confirmation before any paid call. |

## Publication boundary

```
data/publication/*.json  →  scripts/export_web_data.py  →  web/src/data/  →  static build  →  scripts/check_bundle.py
```

- The export script reads only curated files and refuses any dataset that is not marked cleared.
- Items about AI answers need both a cleared dataset and an explicit approval. Unapproved items are dropped from the build, and the page that would show them is not generated.
- The web build refuses to import from research folders.
- The bundle check fails on restricted markers, key-like strings, local paths and unapproved text.

## Web app (`web/`)

Astro static pages with React for the interactive explorer, React Flow for the graph and plain CSS. No server, database, analytics or live AI calls.

## The evidence graph

Nodes are documents, a study, a researcher, an organisation and a correction; edges are named relationships. Positions and the step at which each item appears are part of the data (`data/publication/journeys.json`), so the same file drives the guided tour, free exploration and the list view. The export script rejects edges that point at missing nodes and steps that refer to items not yet shown.

## Testing

`pytest` covers the engine with mocked responses and HTTP, and the publication boundary. `web/qa/qa.mjs` checks pages at three widths, console errors, sideways scrolling, third-party requests, internal links, graph interactions, keyboard use, a phone layout and automated WCAG 2.2 AA rules. Screen readers and real devices have not been tested.

## Dependencies

At the time of release `npm audit` reports five advisories (three moderate, two high) in Astro and packages used by its image tooling. The site is built to static files and does not use the affected image endpoint or dynamic tag names, so they are not expected to reach visitors. Fixed Astro releases require Node.js 22.23.4 or later. On older Node versions, installation also prints engine warnings.
