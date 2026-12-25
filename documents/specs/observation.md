# Observation Specification

## Allowlist policy

An observation is built from an explicit allowlist. It never embeds `GameState` and never starts
with full-state serialization followed by field deletion.

- **OBS-001:** A player MUST see their own concealed tiles.
- **OBS-002:** A player MUST see public discards, melds, flowers, scores, phase/round metadata, and
  visible event history.
- **OBS-003:** A player MUST receive legal semantic actions for their current decision window.
- **OBS-004:** An observation MUST NOT expose opponent concealed tiles, future wall order,
  replacement-pile order, RNG state, or private temporary rule state.
- **OBS-005:** Observation construction MUST be deterministic and side-effect free.
- **OBS-006:** Observation fields MUST carry an independently versioned semantic schema.
- **OBS-007:** Adapter tensor/action-mask encodings MUST consume semantic observation and legal
  actions; they MUST NOT inspect full state.

## Validation

Privacy tests compare an observation against sentinel-hidden opponent/wall values. Property tests
build observations across generated legal states and assert no hidden physical tile IDs appear.
