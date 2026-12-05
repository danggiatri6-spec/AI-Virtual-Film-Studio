# AVFS Character Bible, Environment Bible & Asset Binding (MVP-12.5)

## 1. Asset-First Production Pipeline

```text
Screenplay -> Character Bible -> Character Refs -> Environment Bible -> Environment Refs -> Prop Bible -> Lock -> Storyboard -> Keyframes -> AI Video -> Film Assembly
```

- `plan_storyboard_with_bibles()` enforces that Character and Environment Bibles exist before formal storyboard generation.
- Users may explicitly skip review (`allow_skip_review=True`) for draft exploration, but the system never pretends missing Bible assets exist.

## 2. Core Modules

- `avfs.bible`:
  - `CharacterProfile` (`CHAR_001`, `CHAR_002`, ...): separates immutable identity features from `current_outfit_state`, `costume_variants`, and `temporary_state`.
  - **System Marker Color**: assigns a unique project-wide tracking color (`system_marker_color`) used across UI badges, storyboard bindings, and Blender previews (`build_actor_render_specs`), and explicitly excluded from AI image/video prompts.
  - `EnvironmentProfile` (`ENV_001`, ...): fixes room dimensions, doors/windows, furniture positions, lighting, camera directions, actor movement zones, and immutable spatial features.
  - `PropProfile` (`PROP_001`, ...): tracks dimensions, material, environment binding, and `state_history` across shots.
  - Status lifecycle: `DRAFT` -> `GENERATING` -> `REVIEW` -> `APPROVED` -> `LOCKED` / `FAILED`. Editing a `LOCKED` asset increments `version` and reports `impacted_shots`.
- `avfs.image_gen`:
  - `ImageGenerationProvider` (`MockImageGenerationProvider` for unit tests; `GeminiImageGenerationProvider` for real Gemini/Imagen generation requiring `GEMINI_API_KEY`/`GOOGLE_API_KEY`).
  - `adapt_reference_inputs()` adapts multi-reference inputs cleanly to provider capabilities.
- `avfs.continuity.audit_asset_continuity()`:
  - Audits character identity/reference binding, unexplained outfit changes, character count, environment switches, furniture displacement, and prop state transitions, returning `PASS | WARNING | FAIL | UNKNOWN`.
