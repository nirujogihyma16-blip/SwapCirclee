# SwapCircle three-way matching

## Rule
An edge A -> B means that A's wanted item title matches an item currently offered by B. A valid cycle is A -> B -> C -> A, with three distinct owners.

## Algorithm
1. Load only AVAILABLE items joined to the wanted-item record belonging to the same owner.
2. Group those listings by owner.
3. Enumerate triples of distinct owners and each owner's available listing choices.
4. Compare wanted/offered titles after lowercasing and removing punctuation/extra spaces.
5. Keep a triple only if A wants B's item, B wants C's item, and C wants A's item.
6. Use a stable cycle key to avoid creating the same proposal twice. During one scan, avoid reusing an item in two proposals.
7. Inside a SQLite `BEGIN IMMEDIATE` transaction, create the exchange and its three participants, then reserve all three items.
8. Each participant accepts independently. The proposal changes to `ACCEPTED` only after all three accept. It is not marked completed; all items remain reserved pending a separate completion workflow.

## Complexity
If there are U users and at most I available items per user, the straightforward search is O(U^3 * I^3) in the worst case. For a small college mini-project this is clear and adequate. For a large marketplace, index wanted titles and offered titles to build adjacency lists, then search triangles in the resulting directed graph.

## API
- `POST /api/matches/scan` — discover and create new proposals.
- `GET /api/matches` — list proposals involving the signed-in user.
- `POST /api/matches/<exchange_id>/accept` — record that participant's acceptance.

Matching uses exact title matching (case and punctuation insensitive), not semantic/fuzzy matching. For example, `Laptop` matches `laptop`, but does not automatically match `Dell laptop`.
