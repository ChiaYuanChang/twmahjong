@planned @tw16-mm-2025
Feature: Authoritative legal actions and deterministic reactions
  Every consumer receives the same physical action choices and timing-independent resolution.

  @TWCORE-LEGAL-001 @DEC-005
  Scenario: Only the decision owner receives one discard action per concealed instance
    Given East is in SELF_ACTION with 17 non-flower tiles
    And East has no legal win or kong
    When legal actions are requested for every seat
    Then East receives exactly 17 discard actions carrying its 17 physical IDs
    And South West and North receive no self-actions

  @TWCORE-LEGAL-001 @DEC-005
  Scenario: A caller must discard without drawing
    Given West has just completed a legal pon using p7 IDs 60, 61, and 62
    When West's next legal actions are generated
    Then West receives discard actions for each remaining concealed tile
    And West receives no draw action
    And the live-front index is unchanged

  @TWCORE-MELD-001 @DEC-006
  Scenario: Chi exposes every valid physical sequence choice to the next seat only
    Given East discards m5 copy 1 ID 17
    And South owns m3 copy 0 ID 8, m4 copy 0 ID 12, m6 copy 0 ID 20, and m7 copy 0 ID 24
    When reaction candidates are collected
    Then South receives a chi choice using IDs 8, 12, and 17 for sequence m3-m4-m5
    And South receives a chi choice using IDs 17, 20, and 24 for sequence m5-m6-m7
    And West and North receive no chi choice

  @TWCORE-REACTION-001
  Scenario: Reaction collection offers only physically satisfiable actions
    Given East discards p5 copy 3 ID 55
    And South owns p3 copy 0 ID 44 and p4 copy 0 ID 48
    And West owns p5 copy 0 ID 52 and p5 copy 1 ID 53
    And North owns only one p5
    When reaction candidates are collected
    Then South receives chi and pass
    And West receives pon and pass
    And North receives neither chi nor pon
    And candidate collection does not resolve priority

  @TWCORE-REACTION-002 @DEC-007
  Scenario Outline: Canonical category priority resolves independently of response timing
    Given East's discard opens the submitted reactions <reactions>
    When those responses arrive in every permutation
    Then every permutation resolves <winner>

    Examples:
      | reactions                         | winner              |
      | South chi, West pon               | West pon             |
      | South pon, North exposed kong     | North exposed kong   |
      | South win, West exposed kong      | South win            |

  @TWCORE-REACTION-002 @DEC-007
  Scenario: The nearest clockwise legal winner is the sole winner
    Given East discards a tile on which South and North both submit win
    When the reaction window resolves
    Then South alone wins because South is nearest clockwise from East
    And North receives no settlement
    And North does not enter passed-win state

  @TWCORE-REACTION-002
  Scenario: All passes advance to the next clockwise draw
    Given East's discard offers South chi and West pon
    When South and West both pass
    Then South becomes the next draw owner
    And exactly one live-front draw is scheduled

  @TWCORE-LEGAL-001
  Scenario: An action absent from legal actions cannot mutate state
    Given a snapshot of state and ordered events
    And North is not the decision owner
    When North submits discard of physical ID 0
    Then a typed invalid-action error is raised
    And state and ordered events equal the snapshot

  @TWCORE-LEGAL-001
  Scenario: Physical candidate ordering is stable without consuming state
    Given a decision window with multiple physical choices for chi pon or kong
    When legal actions are requested repeatedly with different concealed hand tuple orders
    Then the same immutable tuple of semantic actions is returned
    And actions are ordered by win concealed kong added kong exposed kong pon chi discard then pass
    And physical IDs within each category are ascending
    And state and ordered events equal the snapshot

  @TWCORE-LEGAL-001
  Scenario: A seat that already responded receives no further actions
    Given a discard reaction window with physically satisfiable claims
    And South has already submitted one response
    When South requests legal actions again
    Then South receives no actions

  @TWCORE-LEGAL-001
  Scenario: Robbing an added kong offers only win and pass
    Given East has proposed an added kong
    And South has a normal winning structure using the proposed fourth tile
    And South is eligible and is not in passed-win state
    When South requests legal actions
    Then South receives win with source rob_kong and pass
    And South receives no chi pon or kong choices

  @TWCORE-LEGAL-001
  Scenario: Initial dealer win follows the extra tile's own replacement chain
    Given East's extra seventeenth dealt tile is spring ID 136
    And its replacement chain draws summer ID 137 followed by north ID 121
    And East has a normal winning structure after initial flower replacement
    And South subsequently replaces a different flower
    When East requests legal actions before any meld or discard
    Then East receives win with source self_draw and winning physical ID 121
    And South's replacement does not change East's winning tile

  @TWCORE-REACTION-001
  Scenario: A complete candidate set becomes an automatic boundary
    Given a discard offers South chi and West pon but gives North no reaction
    When South and West each submit exactly one response in either order
    Then their responses are stored in fixed seat order
    And North owes no response
    And no eligible seat can submit twice
    And the complete window has an automatic decision
    And no meld is applied until advance resolves the window
