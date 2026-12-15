# Local documentation and test commands.
STRUCTURIZR_IMAGE ?= structurizr/structurizr:2026.10.26
PANDOC_IMAGE      ?= pandoc/extra:3.14.0.0-debian
MERMAID_IMAGE     ?= minlag/mermaid-cli:12.0.1
PORT              ?= 8080

ARCH_DIR  := docs/architecture
GENERATED := $(ARCH_DIR)/generated
STRUCTURIZR := docker run --pull never --rm --network none -v "$(CURDIR)/$(ARCH_DIR):/w:ro"

.PHONY: help validate inspect check docs test view mermaid-views mermaid-render mermaid pdf pdf-brief
.DEFAULT_GOAL := help

## help            List the targets
help:
	@awk 'BEGIN { FS = "## " } /^## / { print "  " $$2 }' $(MAKEFILE_LIST)

## validate        Parse the workspace with the locally cached Structurizr image
validate:
	$(STRUCTURIZR) $(STRUCTURIZR_IMAGE) validate -workspace /w/workspace.dsl

## inspect         Report model errors and propagate Structurizr failures
inspect:
	$(STRUCTURIZR) $(STRUCTURIZR_IMAGE) inspect -workspace /w/workspace.dsl -severity ERROR

## check           Validate and inspect the workspace
check: validate inspect

## docs            Check documentation, local links, and mirrored agent instructions
docs:
	python3 scripts/check_docs_consistency.py

## test            Run documentation-tooling and canary unit tests
test:
	python3 -m unittest discover -s tests
	python3 -m unittest discover -s tests/integration
	python3 scripts/codex_agents.py --check

## view            Browse http://127.0.0.1:8080/workspace/1 (PORT=... to override)
view:
	docker run --pull never --rm -p 127.0.0.1:$(PORT):8080 -v "$(CURDIR)/$(ARCH_DIR):/usr/local/structurizr" $(STRUCTURIZR_IMAGE) local

## mermaid-views   Refresh Markdown blocks derived from Structurizr views
mermaid-views:
	mkdir -p "$(GENERATED)/mermaid-export"
	chmod a+w "$(GENERATED)/mermaid-export"
	rm -f -- "$(GENERATED)/mermaid-export/"*.mmd
	$(STRUCTURIZR) -v "$(CURDIR)/$(GENERATED)/mermaid-export:/out" $(STRUCTURIZR_IMAGE) export -workspace /w/workspace.dsl -format mermaid -output /out
	python3 scripts/mermaid_blocks.py sync

## mermaid-render  Render Mermaid fences in Markdown
mermaid-render:
	python3 scripts/mermaid_blocks.py extract
	MERMAID_IMAGE=$(MERMAID_IMAGE) scripts/render-mermaid.sh "$(GENERATED)/mermaid-render"

## mermaid         Refresh derived blocks and render Mermaid fences
mermaid: mermaid-views
	$(MAKE) mermaid-render

## pdf             Build the full architecture PDF on demand
pdf:
	STRUCTURIZR_IMAGE=$(STRUCTURIZR_IMAGE) PANDOC_IMAGE=$(PANDOC_IMAGE) MERMAID_IMAGE=$(MERMAID_IMAGE) ARCH_DIR=$(ARCH_DIR) scripts/architecture-pdf.sh

## pdf-brief       Build the brief architecture PDF on demand
pdf-brief:
	BRIEF=1 STRUCTURIZR_IMAGE=$(STRUCTURIZR_IMAGE) PANDOC_IMAGE=$(PANDOC_IMAGE) MERMAID_IMAGE=$(MERMAID_IMAGE) ARCH_DIR=$(ARCH_DIR) scripts/architecture-pdf.sh
