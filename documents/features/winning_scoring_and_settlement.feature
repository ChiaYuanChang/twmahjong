@implemented @tw16-mm-2025
Feature: Winning, scoring, and settlement remain separate
  The current ruleset validates five melds plus one pair, applies an explicit pattern graph, then transfers points.

  @TWCORE-WIN-001 @DEC-010
  Scenario: Five melds and one pair form the normal winning structure
    Given the 17 non-flower tiles decompose as m1-m2-m3, m4-m5-m6, p2-p3-p4, p7-p7-p7, s5-s6-s7, and pair p9-p9
    When winning legality is evaluated
    Then the hand is a legal normal win with five melds and one pair
    And scoring and settlement have not mutated game state

  @TWCORE-WIN-001 @DEC-010
  Scenario: A household pair-based special hand is not legal in the current ruleset
    Given the 17 tiles are pairs of m1, m2, m3, m4, p1, p2, p3, p4 plus singleton east
    And they have no five-meld-plus-pair decomposition
    When winning legality is evaluated
    Then the hand is not a legal win
    And direct submission of win leaves state and events unchanged

  @TWCORE-WIN-001 @TWCORE-SCORE-001 @DEC-010 @DEC-016
  Scenario Outline: First-turn timing adds exactly one exceptional pattern
    Given a normal winning structure occurs as <timing>
    When patterns are detected and combination rules are applied
    Then <pattern> is present with 16 tai
    And concealed_hand, self_draw, concealed_self_draw_bonus, supplement_win, last_live_draw, and last_discard are absent

    Examples:
      | timing                                                        | pattern       |
      | dealer complete after initial flower replacement              | heavenly_win  |
      | nondealer first live draw before any chi pon or kong           | earthly_win   |
      | nondealer first live draw flower replaced before any call      | earthly_win   |
      | nondealer win on dealer first discard before any chi pon kong  | human_win     |

  @TWCORE-SCORE-001 @TWCORE-SCORE-002 @DEC-011
  Scenario: Ordinary concealed self-draw scores 門清一摸三
    Given a concealed self-drawn hand m123 m456 p234 p777 s567 with pair p99
    And before drawing s7 the wait set was s4 and s7
    And no flower, wind, dragon, flush, or other pattern applies
    When the hand is scored
    Then detected patterns are concealed_hand 1, self_draw 1, and concealed_self_draw_bonus 1
    And total pattern tai is 3
    And game state remains unchanged

  @TWCORE-SCORE-001 @TWCORE-SCORE-002 @DEC-011
  Scenario: A called all-sequence discard win scores only the applicable shape
    Given exposed m123 plus m456 p234 p678 s567 and pair s99
    And s7 was won by discard from the two-code wait s4 or s7
    And the winner has no flowers
    When the hand is scored
    Then all_sequences is present with 2 tai
    And concealed_hand, self_draw, and single_wait are absent

  @TWCORE-SCORE-002 @DEC-011
  Scenario: All eight flowers replace lower flower patterns
    Given a normal winning hand whose owner has all eight flowers
    When exclusions and stacking are applied
    Then all_flowers is present with 8 tai
    And season_set and plant_set are absent
    And every matching_flower entry is absent

  @TWCORE-SCORE-002 @DEC-011
  Scenario: Five concealed triplets replace implied lower hand-shape patterns
    Given four complete concealed triplets, pairs of red and white, and a self-drawn red
    When the hand is scored as five concealed triplets with white as the pair
    Then five_concealed_triplets is present with 8 tai
    And three_concealed_triplets and four_concealed_triplets are absent
    And all_triplets and concealed_hand are absent
    And concealed_self_draw_bonus is absent

  @TWCORE-SCORE-002 @DEC-011
  Scenario: Big three dragons excludes individual dragon tai
    Given a legal hand with red, green, and white triplets plus sequences m123 and p456 and pair s9
    When the hand is scored
    Then big_three_dragons is present with 8 tai
    And no dragon_triplet entry is present

  @TWCORE-SETTLE-001 @DEC-012
  Scenario: A nondealer discard payment without dealer involvement uses base plus tai
    Given South wins a 4-tai hand on West's discard
    And East is dealer with repeat count 0
    When the round is settled
    Then West transfers 1800 points to South
    And East and North transfer 0
    And total score across all seats remains 120000

  @TWCORE-SETTLE-001 @DEC-012
  Scenario: Dealer repeat tai is evaluated for every self-draw payer
    Given East is dealer at repeat count 2
    And East self-draws a 3-tai hand
    When the round is settled
    Then South West and North each transfer 2600 points to East
    And East gains 7800 points
    And total score across all seats remains 120000

  @TWCORE-SETTLE-002 @DEC-002
  Scenario: A nondealer win advances dealer only after settlement
    Given East is dealer at repeat count 1
    And South has a settled winning result
    When progression is applied
    Then score transfers precede round_ended
    And South becomes dealer
    And repeat count resets to 0

  @TWCORE-SETTLE-001 @DEC-013
  Scenario: Exhaustive draw has no payment and retains dealer
    Given West is dealer at repeat count 2
    And a required wall draw cannot be satisfied
    When the hand ends as exhaustive draw
    Then every score is unchanged
    And West remains dealer at repeat count 3

  @TWCORE-SCORE-001 @TWCORE-SCORE-002 @DEC-011
  Scenario: Pattern detection preserves overlapping candidates before combination
    Given a legal self-drawn hand with five concealed triplets
    When independent patterns are detected
    Then three_concealed_triplets, four_concealed_triplets, and five_concealed_triplets are all candidates
    And every candidate has a stable ID, canonical tai, and supporting evidence
    When combination rules are applied
    Then only five_concealed_triplets remains from that family
    And excluded candidates name the retaining pattern as their exclusion reason

  @TWCORE-SCORE-002 @DEC-016
  Scenario: The exclusion reason is the highest-tai retained dominator
    Given an earthly win whose hand has five concealed triplets
    When combination rules are applied
    Then concealed_hand is excluded by earthly_win rather than five_concealed_triplets
    And three_concealed_triplets is excluded by five_concealed_triplets, never by an excluded pattern

  @TWCORE-SCORE-002 @DEC-016
  Scenario: Mutually exclusive candidates are invalid input
    Given a candidate set containing both big_three_dragons and little_three_dragons
    When combination rules are applied
    Then the candidate set is rejected instead of keeping the higher pattern

  @TWCORE-SCORE-001 @DEC-016
  Scenario: A replacement draw that empties the wall does not qualify the next discard
    Given the final wall tile was taken as a flower or kong replacement
    And that player's following discard is won by another player
    When patterns are detected
    Then last_discard is absent

  @TWCORE-SETTLE-001 @DEC-012 @DEC-016
  Scenario: Settlement rejects scoring that differs from canonical scoring
    Given a legal win whose canonical scoring has no all_triplets
    And the supplied scoring adds all_triplets with its catalog tai
    When settlement is requested
    Then an invalid-action error is raised
    And scoring that differs only in pattern evidence text is accepted

  @TWCORE-SETTLE-001 @DEC-012
  Scenario: Invalid scoring context leaves the game unchanged
    Given a legal win is selected
    And scoring names a different winning tile or source
    When settlement is requested
    Then an invalid-action error is raised
    And state, scores, events, and the owned random stream remain unchanged

  @TWCORE-SETTLE-002 @DEC-002
  Scenario: Settlement and dealer progression complete a deterministic match
    Given an East dealer exhaustive draw followed by an East dealer win
    And South, West, and North each win to take the next dealer tenure
    And East then wins from North dealer
    When each completed round is advanced
    Then the repeat count progresses from 0 to 1 to 2 before resetting on rotation
    And the match ends after six completed hands
    And the same seed and decisions produce identical scores, ranking, events, and successive walls

  @TWCORE-SETTLE-002 @DEC-002
  Scenario: Negative score after settlement ends the game before a new deal
    Given a settled payment makes a player's score negative
    When progression is applied
    Then game_ended is emitted without round_started
    And the final result contains the settled scores
