# Second Life Adapter

This adapter will connect a Second Life bot using LibreMetaverse.

## Implementation requirements

- Verify all API calls against the exact LibreMetaverse package/source revision selected for this project.
- Keep credentials outside the repository (environment variables or .NET user secrets).
- Report actual bot capabilities to FilmStudio Core.
- Translate studio semantic actions into platform calls.
- Never treat approximate movement as precise stage navigation.
- Expose observed state and execution errors without inventing position or animation certainty.

The adapter is intentionally not wired to unverified library calls yet.
