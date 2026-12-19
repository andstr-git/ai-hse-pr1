## Purpose

Let a reviewer inspect removed definitions and verify where they were used before a change.

## ADDED Requirements

### Requirement: Report removed definitions

The impact report SHALL show definitions that exist only in the base snapshot and resolve their
callers using the head snapshot.

#### Scenario: A removed helper had a caller

- **WHEN** a report compares the removal of `get_flat_dependant`
- **THEN** the report shows the removed node and looks for its callers in `HEAD`

### Requirement: Show source revisions

The impact report SHALL label the source revision for each node and read its selected source
snippet from `HEAD`.

#### Scenario: Select a removed helper

- **WHEN** a reviewer selects the removed definition of `get_flat_dependant`
- **THEN** the report displays the stored file and line and loads the source snippet from `HEAD`
