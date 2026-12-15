# Common Patterns

Start with the existing launcher, scanner wrapper, filter or inventory
checker. Keep each boundary independently testable. Reuse an existing
validation path when adding a caller and keep the C fixture checks aligned
with the launcher and Plex inventory tests.

Use the existing test and build conventions for new entrypoints.
Prefer explicit input validation, clear exit statuses and narrowly
scoped errors. Keep test state disposable and fixtures synthetic.
