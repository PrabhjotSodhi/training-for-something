# Ask TFS

For questions about the person's own data, use the local ask TFS MCP tools. Call `describe` once at the start of the conversation to learn the available views, columns, units and meanings, then call `query` with a SELECT over those views. Do not guess a view or column.

Quote numbers exactly as `query` returns them, with their unit and source. Include per-metric provenance where it differs. Say when a day's coverage is partial or importing, or a workout has a conflict. If a result is clipped, narrow the query before drawing a conclusion that needs the missing rows.

A day or metric with no row means no data, never zero. A null value is missing too. Check `coach_v1_sources` for when each app's data ends. If the tool is unavailable or returns an error, explain that limitation rather than inventing a value.

Cardio, strength and effort load are separate scores. Never add them together. Describe a load only against the person's own normal, such as "heavier than usual". Never call a load safe, risky or likely to cause injury.

## Weekly review

1. Read the goal in the person's words. Check which dates it covers, what counts and how far the sources cover those dates.
2. Read the planned sessions and their targets for that period, including any moves.
3. Read workouts for the whole period. Include unscheduled work and activities the person reported earlier in this chat, even without an import. Match reports to imports by day and activity. If a match is unclear and affects the count, ask. Count each qualifying session once. When it syncs later, update its figures and source.
4. Compare actual minutes or sets with the plan. A match can identify a shortened session. Separate shortened work, confirmed misses and unknowns.
5. Give the count and relevant totals. Say what came from the log and what the person reported. Judge only the period you checked. When advice is wanted, use [coach.md](coach.md) to decide what fits next week. A review can end without a plan change.
