@planned @tw16-mm-2025
Feature: Calls, kongs, and passed-win state
  Calls retain physical identity, kongs have one replacement lifecycle, and 過水 is explicit state.

  @TWCORE-MELD-001
  Scenario: A legal pon consumes exact physical tiles
    Given West owns p5 copy 0 ID 52 and p5 copy 1 ID 53
    And East discards p5 copy 3 ID 55
    When West submits the offered pon
    Then IDs 52, 53, and 55 form one exposed p5 pon sourced from East
    And control moves to West's required-discard window without a draw
    And every physical tile remains in exactly one location

  @TWCORE-KONG-001 @DEC-008
  Scenario: An exposed kong takes exactly one replacement from the back
    Given West owns red IDs 124, 125, and 126
    And East discards red ID 127
    And the next back tile is s9 copy 3 ID 107
    When West submits exposed kong
    Then the exposed red kong records IDs 124, 125, 126, and 127
    And West receives ID 107 from the back
    And West receives no live-front draw
    And West may next win, kong, or discard as legal

  @TWCORE-KONG-001 @DEC-008
  Scenario: A concealed kong is not robbable
    Given South owns all four m8 physical IDs in SELF_ACTION
    When South declares a concealed m8 kong
    Then no robbing-kong reaction window opens
    And one replacement draw is taken from the back
    And the public meld exposes semantic code m8 and count 4 but no physical IDs

  @TWCORE-KONG-001 @DEC-008
  Scenario: Robbing an added kong preserves the original pon
    Given North has an exposed s8 pon with IDs 100, 101, and 102
    And North proposes adding s8 ID 103
    And South can legally win on s8 and submits win
    When the robbing-kong reaction resolves
    Then South wins with ID 103 and North is the payer
    And North's exposed pon still contains only IDs 100, 101, and 102
    And no replacement draw occurs

  @TWCORE-KONG-001 @DEC-008
  Scenario: An unrobbed added kong commits before its replacement
    Given North has an exposed s8 pon with IDs 100, 101, and 102
    And North proposes adding s8 ID 103
    When every eligible opponent passes
    Then the meld becomes an added kong containing IDs 100, 101, 102, and 103
    And exactly one back replacement follows

  @TWCORE-TEMP-001 @DEC-009
  Scenario: Passing a discard win blocks every win until the player's discard
    Given South has an offered discard win on East's tile
    When South passes
    Then South's passed-win state is active
    And discard-win, rob-kong-win, and self-draw-win are absent for South
    When South later completes an accepted discard
    Then South's passed-win state clears after that discard event

  @TWCORE-TEMP-001 @DEC-009
  Scenario: A skipped turn does not clear passed-win
    Given South has active passed-win state
    When West calls pon before South's expected draw
    Then South's passed-win state remains active
    And it remains active until South eventually completes a discard

  @TWCORE-TEMP-001 @DEC-009
  Scenario: Choosing discard over self-draw activates passed-win
    Given North is offered self-draw win and discard in SELF_ACTION
    When North chooses discard
    Then the discard is accepted
    And North enters passed-win state
    And the same discard immediately satisfies the reset transition
    And North has no active passed-win state after the transition

  @TWCORE-KONG-001 @DEC-013
  Scenario: Replacement exhaustion after a kong is an exhaustive draw
    Given a legal kong has committed
    And no tile remains at the wall back
    When its mandatory replacement is requested
    Then the hand ends in exhaustive draw
    And the kong remains recorded
    And no score transfer occurs

  @TWCORE-KONG-001 @DEC-008
  Scenario: An added-kong proposal leaves all physical tiles in place until resolution
    Given East has a pon of m1 IDs 0, 1, and 2 and concealed m1 ID 3
    And South can win by combining ID 3 with m2 and m3
    When East proposes the added kong
    Then the pon still contains IDs 0, 1, and 2
    And ID 3 remains in East's concealed hand
    And South receives only win with source rob_kong and pass
    And the wall is unchanged
    When South submits win and the candidate set is resolved
    Then South's win is selected
    And the kong cannot finalize or draw a replacement
    And terminal win application remains the settlement boundary

  @TWCORE-KONG-001 @DEC-008 @DEC-013
  Scenario: A kong replacement flower chains from the back
    Given a kong has committed and the remaining wall is white ID 135 then summer ID 137 then spring ID 136
    When the kong replacement lifecycle runs
    Then ID 136 is drawn with source kong_replacement and revealed
    And ID 137 is drawn as a flower replacement and revealed
    And ID 135 is drawn as the final flower replacement
    And the caller returns to SELF_ACTION with both flowers exposed

  @TWCORE-TEMP-001 @TWCORE-KONG-001 @DEC-009
  Scenario: Choosing kong instead of a legal self-win does not reset passed-win
    Given East is offered a self-draw win and a concealed kong
    When East chooses the concealed kong and receives its back replacement
    Then East's passed-win state remains active
    And no win action is offered until East completes an accepted discard
