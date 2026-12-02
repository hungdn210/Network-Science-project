.DEFAULT_GOAL := all
UV ?= uv
UV_CACHE_DIR ?= $(CURDIR)/.uv-cache
export UV_CACHE_DIR

.PHONY: test test-all data core rq2 rq3 supporting figures all
test data figures:
	$(UV) run --locked python -m wtad $@

core:
	$(UV) run --locked python -m wtad core $(CORE_ARGS)

all:
	$(UV) run --locked python -m wtad all $(ALL_ARGS)

rq3:
	$(UV) run --locked python -m wtad rq3 --real $(RQ3_ARGS)

rq2:
	$(UV) run --locked python -m wtad rq2 --synthetic

test-all:
	$(UV) run --locked python -m wtad test --all

supporting:
	$(UV) run --locked python -m wtad supporting --s2
