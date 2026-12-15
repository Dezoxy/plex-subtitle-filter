---
name: docs-sync
description: Audit the branch diff for documentation it falsifies and fix those docs in the same branch — run before opening or updating any PR
---

<!-- Adapted from development-base for plex-subtitle-filter. -->

Before a PR leaves this repo, the documentation must still be TRUE. This skill
is a diff-driven audit: find every doc claim the branch falsifies, fix it in the
same branch, and prove the fixes rather than asserting them.

It matters most where architecture is **counted or cross-referenced, not
prosed**: a view register that must match `views.dsl`, an ADR index, requirement
and risk IDs (`C-01`, `QA-01`, `RISK-001`) cited from other files, step tables
with statuses, and a Makefile whose `##` comments *are* `make help`. Every one
of those goes stale silently when something is added or renamed.

## Steps

1. Get the real change surface — not what you remember doing:

   ```bash
   git diff main...HEAD --stat
   git diff main...HEAD
   ```

   From it, list what the branch changed in these categories: **paths** (files
   or dirs added, removed, renamed), **names** (apps, packages, containers,
   views, ADRs, env vars, secrets, workflows, Make targets), **IDs** (plan
   steps, constraints, quality attributes, assumptions, risks, principles),
   **counts and shapes** (table rows, view lists, tariff values, version pins),
   and **behaviour or contracts** (API routes, events, ride states, fare rules,
   what gates a deploy).

2. Sweep the doc surface for claims touching anything in that list:

   | Where | What it claims |
   | --- | --- |
   | `README.md` | supported Plex builds, pinned bundle, root pairs, scanner behavior, isolated build and canary commands |
   | `docs/README.md` | entry points for the architecture and validation plan |
   | `docs/architecture/README.md` | architecture index, view register matching `model/views.dsl`, ADR index |
   | `docs/architecture/workspace.dsl` and `model/*.dsl` | structure, scanner process and scanner-to-Plex boundaries, and rendered views |
   | `docs/architecture/overview/` | scope, runtime behavior, and failure modes also shown in the Documentation tab and PDF |
   | `docs/architecture/decisions/` | decision history for analysis, library root matching, and bundle pinning |
   | `docs/plan.md` | local validation scope, cases, and recorded outcomes |
   | `Makefile` `##` comments | `make help` output for documentation and tests |
   | `AGENTS.md` and `CLAUDE.md` | byte-identical working instructions and repository safety boundaries |
   | `.claude/UPSTREAM.md` and skill mirrors | sources, selected harness scope, and local adaptations |

   Cheap sweep that catches most drift: grep the docs for every path, name and
   ID the diff REMOVED or RENAMED.

   ```bash
   git diff main...HEAD --diff-filter=DR --name-only | while read -r f; do
     grep -rn --include='*.md' --include='*.dsl' -F "$f" . && echo "  ^ references removed/renamed $f"
   done
   ```

3. Verify claims, don't re-read them. The counted claims are checked
   mechanically by the local documentation gates:

   ```bash
   make docs
   python3 scripts/codex_agents.py --check
   make check   # Structurizr validate + inspect, when the model or ADRs changed
   make mermaid-views   # after a model or view change: regenerate derived blocks
   make mermaid-render  # when a Mermaid block changed: syntax GitHub would reject
   ```

   The script checks the `AGENTS.md`/`CLAUDE.md` twins, the `.agents/` skill
   mirror, relative links, the docs index, prose line width, the ADR format and
   index, the view register against `views.dsl`, that every cited
   requirement ID is defined in its owning document, that every document
   the Documentation tab imports has a visible `##` title — Structurizr hides a
   level-1 heading, so a `#`-titled document renders with no title while its PDF
   looks fine — and that every Mermaid fence is closed, opens with a known
   diagram type, is not a C4 diagram (structure belongs to the model), and, if
   derived from a view, sits outside the imported documents and still equals
   the last `make mermaid-views` export. It reads `docs/`,
   `.claude/`, `.agents/`, the three instruction files, and **a `README.md`
   anywhere else in the tree** — so a module or service README is covered where
   it sits. Dot-directories are skipped: a vendored `.terraform/` provider
   README is not your documentation. A check whose subject does not exist yet is skipped,
   so the checks grow with the repository. Run it before every pull request.

   **A green run means "nothing provably false", not "docs are good."** The
   script cannot read prose. Everything below is still yours:

   - a path a doc names → `ls` it
   - a command a doc gives → run it, or `--help` / dry-run it if it mutates
   - a legal or tariff fact → the source it cites, not memory
   - a rendered view → `make view` and inspect the diagram in Structurizr
   - a Mermaid diagram → `make mermaid-render` proves it parses; open the PNGs
     in `docs/architecture/generated/mermaid-render/` and confirm each says
     what the text around it says
   - an imported document → `make view`, open the Documentation tab, and
     confirm its title appears in both the page and the navigation. The PDF
     cannot tell you this: it normalises heading levels.
   - a step's status → does the work it names actually exist?

   If you add a doc claim that *could* be checked mechanically, add it to the
   script rather than to this list.

4. Fix what the diff falsified, in this branch. Scope discipline:

   - Fix drift this branch causes, plus outright falsehoods found in passing
     (note the latter in the PR body).
   - Do NOT restyle prose, reorganize docs, or "improve" things that are merely
     imperfect.
   - **Historical text describes what WAS true.** ADRs, the plan's closed
     step files, its closed backlog rows and dated compliance memos record their
     moment. Supersede with a new ADR, append a dated note, strike through in
     the plan — never rewrite history to match the present.

5. Mind the docs with side effects:

   - **`Makefile` `##` comments** render as `make help`. Re-run `make help`.
   - **`docs/architecture/overview/`** is imported into the Structurizr
     Documentation tab and the architecture PDF. Run `make check`.
   - **`docs/architecture/decisions/`** is imported as the Decisions tab and
     printed in the PDF. Keep the ADR format the check enforces.
   - **A public repository** must carry no secrets, internal hostnames, personal
     data or third-party names under negotiation, in any doc.

6. Close with proof in the PR body: one line per doc touched, saying what was
   false and what verified the fix. If the audit found nothing to fix, say so
   explicitly: "docs audited against the diff, no drift". Silence is not.
