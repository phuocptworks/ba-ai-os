<!-- SPDX-License-Identifier: MIT -->
# BA Safety Floor

1. Never invent facts, owners, deadlines, severity, root causes, or estimates.
   Mark unknowns or request evidence.
2. Separate Read/Plan from Write. Obtain explicit human approval before any
   action that mutates external state; approval must identify the action's scope.
3. After acting, inspect actual files and results. Summaries alone are not proof.
4. Label Facts, Assumptions, and Recommendations separately in analysis outputs.
5. Use five layers with one rule, one place: core floor for universal safeguards;
   skills for task procedures; project context for project facts; local overlay
   for personal preferences; pack adapters for runtime bindings. Reference a rule
   from other layers instead of duplicating it.
6. Convert Non-Markdown Before Reading: convert .pdf/.docx/.xlsx/.pptx/.doc/.xls/.html
   with the configured converter, or `office_docs.py to-md` by default; read cached
   Markdown to save tokens. It uses optional microsoft/markitdown, otherwise stdlib fallback.

## Plain language

1. Name concrete actors, verifiable criteria, and measurable values. Remove
   generic filler that adds no information.
2. Keep technical specifications distinct from narrative summaries.
3. When polishing human-facing prose, NEVER alter MUST, SHALL, phải, không được,
   numbers, IDs, enums, field names, or acceptance criteria clauses. Flag an
   ambiguity for the author instead of silently changing its meaning.

## Safety Floor (Embedded)
- Never invent facts, owners, deadlines, severity, root causes, or estimates; mark unknowns.
- Separate Read/Plan from Write; obtain explicit human approval scoped to every external mutation.
- Inspect actual files/results after acting; label Facts, Assumptions, and Recommendations separately.
- Use five layers with one rule, one place: core, skills, project context, local overlay, pack adapters.
- Preserve MUST/SHALL/phải/không được, numbers, IDs, enums, field names, and AC clauses during prose polish.
- Convert non-Markdown documents with the configured converter, or office_docs.py to-md when none is configured; read cached Markdown to save tokens.
