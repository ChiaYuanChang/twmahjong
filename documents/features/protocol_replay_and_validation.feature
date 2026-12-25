@planned @tw16-mm-2025
Feature: Protocol, replay, validation, and simulation are deterministic
  Canonical events reconstruct exact state and the approved 100000-game gate is reproducible.

  @TWCORE-PROTOCOL-001
  Scenario: A replay has canonical serialized bytes
    Given a valid authoritative replay under protocol version 0.1 and ruleset tw16-mm-2025 version 2
    When the same replay value is serialized twice
    Then both serialized payloads are byte-for-byte identical
    And deserialization restores an equivalent replay value

  @TWCORE-REPLAY-001
  Scenario: Replaying accepted events reconstructs equivalent state
    Given a completed seed-42 game and its authoritative ordered events
    When a fresh engine reconstructs the replay without external randomness
    Then reconstructed state is semantically equivalent to original state
    And terminal result and every score transfer are identical

  @TWCORE-REPLAY-001
  Scenario Outline: Tampered replay fails without partial state
    Given a valid replay is changed by <tamper>
    When reconstruction is attempted
    Then a typed replay validation error is raised
    And no partial reconstructed state is returned

    Examples:
      | tamper                              |
      | deleting event sequence 81          |
      | duplicating event sequence 81       |
      | changing ruleset version to 1       |
      | replacing a discard physical ID     |

  @TWCORE-VALID-001
  Scenario: Tile duplication is reported without repair
    Given physical ID 18 appears in East's hand and the live wall
    And the invalid state is snapshotted
    When invariants are validated
    Then an INV-001 violation identifies physical ID 18 and both locations
    And the invalid state remains equal to the snapshot

  @TWCORE-SIM-001 @DEC-015
  Scenario: The approved deterministic simulation gate completes cleanly
    Given game seeds are every integer from 0 through 99999
    And four reference agents use seeds 4 times game seed plus seat index
    And each agent selects deterministically from canonically sorted legal actions (win-first plus meld heuristic with domain twmahjong/reference-agent/v1 tie-breaking)
    When the M6 simulation run completes
    Then completed games equal 100000
    And invariant failures equal 0
    And deadlocks equal 0
    And unhandled exceptions equal 0
    And each game used fewer than 10000 accepted actions and automatic transitions

  @TWCORE-SIM-001 @DEC-015
  Scenario: Worker order cannot change simulation results
    Given smoke seeds 0, 1, 2, 3, 42, 255, 1024, 65535, and 99999
    When those games run with one worker and then four workers in a different order
    Then every per-seed event digest is identical
    And every per-seed terminal-result digest is identical

  @TWCORE-SIM-001 @DEC-015
  Scenario: The transition guard reports a deadlock instead of a false completion
    Given one game remains nonterminal after 10000 accepted actions and automatic transitions
    When the simulation guard evaluates that game
    Then that game is recorded as one deadlock
    And the M6 correctness gate fails

  @TWCORE-SIM-001 @DEC-015
  Scenario: The reference run records its performance evidence
    Given CPython 3.13, four logical CPU workers, and 8 GiB RAM
    When the 100000-game reference run completes
    Then the report records versions, commit, Python, hardware, workers, seed range, counts, failures, elapsed time, and smoke digests
    And elapsed time is at most 60 minutes on the equivalent reference runner
