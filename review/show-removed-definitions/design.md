## Context

The impact report builds nodes from the snapshots named by the two Git revisions.

## Decisions

Keep each removed definition and its location from `BASE`. Resolve all callers against the `HEAD`
graph so the report shares a single graph traversal with newly added and modified definitions.

Label the source revision when rendering any location. Open all source snippets against `HEAD`
using the file and line stored in the node.
