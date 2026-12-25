@planned @tw16-mm-2025
Feature: Event and observation projections do not leak hidden information
  Authoritative replay is privileged; player and spectator views are built from explicit allowlists.

  @TWCORE-OBS-001 @DEC-014
  Scenario: A player sees only allowlisted private information
    Given opponent concealed IDs and future wall IDs use sentinel values
    When East builds an observation
    Then East sees East's own concealed physical IDs and semantic codes
    And East sees public discards, melds, flowers, scores, phase, round metadata, and visible events
    But no opponent concealed sentinel appears
    And no future front or back sentinel appears
    And no seed or RNG state appears

  @TWCORE-PROTOCOL-001 @TWCORE-OBS-001 @DEC-014
  Scenario: A concealed draw has actor-private and opponent-public projections
    Given East draws m5 copy 2 ID 18 from the live front
    When the draw event is projected
    Then East's projection contains ID 18 and semantic code m5
    And South West North and spectator projections contain actor East and source live
    But those projections contain neither ID 18 nor code m5

  @TWCORE-PROTOCOL-001 @DEC-014
  Scenario: A concealed kong exposes code and count but not opponent physical IDs
    Given South declares a concealed m8 kong using IDs 28, 29, 30, and 31
    When the kong event is projected
    Then South sees all four IDs
    And East West North and spectators see concealed_kong, m8, and count 4
    But they see none of IDs 28, 29, 30, and 31

  @TWCORE-PROTOCOL-001 @DEC-014
  Scenario: Reaction candidates and passed-win state remain private
    Given North can win East's discard and submits pass
    When the reaction window closes without a selected action
    Then North's projection records North's candidate, pass, and active passed-win state
    And the authoritative replay records the full candidate and response
    But other player and spectator projections expose only reaction_window_closed

  @TWCORE-PROTOCOL-001 @DEC-014
  Scenario: Default event export never exposes the deterministic seed
    Given an authoritative replay contains seed 42 and the complete wall
    When player, spectator, and default event projections are requested after game end
    Then none of those exports contains seed 42, wall order, or RNG stream
    And only an explicitly privileged authoritative export contains them

  @TWCORE-PROTOCOL-001 @DEC-014
  Scenario: A terminal win reveals only the winner's final concealed hand
    Given South wins while East West and North retain concealed tiles
    When terminal events are projected
    Then South's final hand and scoring evidence are public
    But East West and North concealed physical IDs remain hidden

  @TWCORE-OBS-001
  Scenario: Observation legal actions match the game facade without mutation
    Given East is eligible to act
    And state and ordered events are snapshotted
    When East builds an observation
    Then its legal actions equal Game.legal_actions for East including physical IDs
    And state and ordered events equal the snapshot
