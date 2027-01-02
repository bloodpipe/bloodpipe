# Specification quality checklist: `check` (slice 005)

**Purpose**: Validate the specification's completeness before planning.
**Created**: 2027-01-01
**Feature**: [spec.md](../spec.md)

## Content quality

- [x] Names the governing brief revision, milestone and backlog tasks (T23 to T25).
- [x] Keeps the brief's IDs (US5, FR-08, FR-09, AC-07, SC-03, SC-04, V06, V13) and uses collision-free new prefixes (`CHK`, `POL`, `REC`, `SO-5x`).
- [x] Lists permitted exclusions with their basis, including slices 011 and 013.
- [x] Written for the brief's users (CI maintainer, OpenCode user); implementation detail confined to the plan and data model.

## Requirement completeness

- [x] No `NEEDS CLARIFICATION` markers remain; two escalations (E1, E2) carry stated defaults.
- [x] Every requirement is testable: each acceptance scenario gives exact values from section 12 or hand-derived vectors.
- [x] Success criteria are measurable (SO-50 to SO-55).
- [x] Edge cases cover equality, just over, zero baseline, decrease, 2^64 - 1, partial sides, failed jobs, detected changes, interrupts and broken pipes.
- [x] Scope is bounded; slice 011 and 013 interactions are stated (CHK-04, POL-14, POL-15).
- [x] Memory budget stated as physical footprint (SO-55).

## Feature readiness

- [x] Every functional requirement maps to at least one acceptance scenario or success criterion.
- [x] AC-07's four sentences each have a scenario (1, 2, 3 to 5, and slice 003's plain diff).
- [x] V13's two halves each have a scenario (17, 18).

## Notes

- The owner decided E1 (runtime limit required) and E2 (`--strict`, `--summary`, `--fields` on `check`) on 1 January 2027, both as proposed.
