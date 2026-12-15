# Architecture

Start with [scope and failure modes](overview/01-scope.md). Operators
can then check the [runtime contract](../../README.md#runtime-contract).
Maintainers should compare the [filter](../../src/filter.c),
[scanner wrapper](../../runtime/scanner) and
[launcher](../../runtime/start) with the decisions below.

## Decisions

| Record | Status | What it explains |
| --- | --- | --- |
| [0001](decisions/0001-filter-at-analysis.md) | Accepted | Why filtering happens before catalogue writes |
| [0002](decisions/0002-match-library-roots.md) | Accepted | Why each input directory has its own target |
| [0003](decisions/0003-pin-the-bundle.md) | Accepted | Why deployment and version selection are separate |
| [0004](decisions/0004-qualify-scanner-changes.md) | Accepted | How to compare stock and filtered scans |
| [0005](decisions/0005-qualify-release-bundles.md) | Accepted | How to publish the tested bundle |
| [0006](decisions/0006-qualify-image-candidates.md) | Accepted | How to qualify a proposed image |

## View register

Cache `structurizr/structurizr:2026.10.26` locally before using Docker.
Open the [workspace](workspace.dsl) with `make view`. The
[views](model/views.dsl) share a single model. The register describes
the patch and its integration boundary. No live host is represented.

| Key | Audience and question | Scope and selection | Omissions | Evidence and review trigger | Visual check |
| --- | --- | --- | --- | --- | --- |
| SystemContext | Operator. Who uses the patch and where does Plex fit? | Context. Direct participants only. | Host layout and playback clients | [Runtime contract](../../README.md#runtime-contract), revisit on boundary changes | Reviewed in Structurizr 2026.10.26 |
| Containers | Maintainer. Where does filtering run and how is it checked? | Applications. Launcher, scanner path and inventory checker. | Deployment tools and database internals | [Runtime](../../runtime/) and [checker](../../scripts/check_inventory.py), revisit on process changes | Reviewed in Structurizr 2026.10.26 |

## Evidence

Use the [validation plan](../plan.md) for a new build. Compatibility
entries describe tested binaries. They cannot establish that an operator
mounted the right files or that a player honors the catalogue.
