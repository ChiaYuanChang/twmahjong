@planned @tw16-mm-2025
Feature: Deterministic game lifecycle
  The current ruleset owns a 144-tile wall, exact deal order, ordered replacements, and one East round.

  @TWCORE-FOUNDATION-001
  Scenario: The public Python API exposes the Taiwanese sixteen-tile ruleset
    Given the installed twmahjong library
    When Game and Taiwanese16 are imported from twmahjong
    Then a Game created with Taiwanese16 uses ruleset tw16-mm-2025 version 2
    And TW16MM2025 refers to the same ruleset class

  @TWCORE-DOMAIN-001 @DEC-001
  Scenario: The canonical physical catalog is complete and ordered
    Given the unshuffled tw16-mm-2025 version 2 catalog
    When its physical instances are enumerated in canonical order
    Then it contains every physical ID from 0 through 143 exactly once
    And physical ID 0 is m1 copy 0
    And physical ID 71 is p9 copy 3
    And physical ID 134 is white copy 2
    And physical ID 143 is bamboo_flower

  @TWCORE-ENGINE-001 @DEC-003
  Scenario: The same seed creates the same physical wall
    Given two fresh games use wall shuffle twmahjong-wall-shuffle-v1
    When both games start with seed 42
    Then their ordered 144 physical wall instances are identical
    And their first eight wall IDs are 117, 125, 12, 62, 3, 50, 48, and 80
    And their first back replacement IDs are 35, 54, 37, 103, 141, 102, 32, and 134
    And SHA-256 over one-byte wall IDs is 2ba38f2845eeed8c3231593c0614030965f4ea30cba6fcdbeb5d29bb7bed0b31
    And their initial deal events are byte-for-byte identical

  @TWCORE-ENGINE-002 @DEC-003
  Scenario: Initial packets produce dealer seventeen and other seats sixteen
    Given an ordered wall fixture whose front physical IDs are 0 through 64
    When four packets of four are dealt East South West North and East receives the extra tile
    Then East owns IDs 0..3, 16..19, 32..35, 48..51, and 64
    And South owns IDs 4..7, 20..23, 36..39, and 52..55
    And West owns IDs 8..11, 24..27, 40..43, and 56..59
    And North owns IDs 12..15, 28..31, 44..47, and 60..63
    And the concealed counts are respectively 17, 16, 16, and 16

  @TWCORE-ENGINE-002 @DEC-004
  Scenario: Initial replacement is seat ordered and chains replacement flowers
    Given East's initial tiles contain spring ID 136
    And South's initial tiles contain plum ID 140
    And the next back draws are winter ID 139, m9 copy 3 ID 35, and p9 copy 3 ID 71
    When initial flower replacement completes
    Then East reveals spring followed by winter and receives ID 35
    And only then South reveals plum and receives ID 71
    And East and South retain their required non-flower counts
    And tile conservation holds

  @TWCORE-ENGINE-003 @DEC-005
  Scenario: Draw and discard advance through an explicit reaction window
    Given South owns 16 non-flower tiles in DRAW
    And the live front is m5 copy 2
    When South draws m5 copy 2 and discards an older p9 copy 0
    Then tile_drawn precedes tile_discarded in the authoritative event stream
    And p9 copy 0 is public in South's discard area
    And the phase is REACTION before any next draw

  @TWCORE-ENGINE-004 @DEC-013
  Scenario: A failed chained replacement ends in exhaustive draw
    Given the final back tile is winter and a kong replacement is required
    When winter is drawn and revealed as the kong replacement
    And no tile remains for winter's flower replacement
    Then the hand ends as an exhaustive draw
    And no discard or score transfer follows
    And the dealer remains dealer with repeat count increased by one

  @TWCORE-SETTLE-002 @DEC-002
  Scenario Outline: Dealer progression is canonical
    Given <dealer> is dealer with repeat count <before>
    When the hand outcome is <outcome>
    Then the next dealer is <next_dealer>
    And the next repeat count is <after>

    Examples:
      | dealer | before | outcome             | next_dealer | after |
      | East   | 0      | East wins           | East        | 1     |
      | East   | 1      | South wins          | South       | 0     |
      | West   | 2      | exhaustive draw     | West        | 3     |

  @TWCORE-SETTLE-002 @DEC-002
  Scenario: North dealer losing tenure ends the East-round game
    Given North is dealer and every score is nonnegative
    When East wins the settled hand
    Then dealer tenure would advance beyond North
    And the game enters GAME_END
    And final ranking is descending score with fixed seat order as the exact-tie breaker

  @TWCORE-ENGINE-004
  Scenario: A terminal game rejects another action
    Given a game has reached GAME_END
    When any player submits another action
    Then a terminal state error is raised
    And state and event sequence remain unchanged

  @TWCORE-ENGINE-003
  Scenario: An empty reaction window advances explicitly without a pass action
    Given the minimal engine has no implemented non-pass reaction candidates
    When East applies a legal discard
    Then the phase is REACTION with an empty candidate window and a pending discard
    And the current decision is automatic
    And no player has a pass action
    When the caller advances the automatic boundary
    Then South draws from the live front and completes any flower replacements
    And South enters SELF_ACTION unless a required draw exhausts the wall

  @TWCORE-ENGINE-004 @DEC-013
  Scenario: Exhaustive draw closes the round before explicit continuation
    Given the next required front draw has no remaining tile
    When the automatic draw boundary advances
    Then the phase is ROUND_END with a wall_exhausted round result
    And the game is not terminal
    And any submitted round action raises a terminal state error without mutation
    When the caller explicitly advances the round-end boundary
    Then the same dealer starts the next round with repeat count increased by one
    And no score transfer occurs
