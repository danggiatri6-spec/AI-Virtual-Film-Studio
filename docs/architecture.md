# Architecture

## Product principle

AI Virtual Film Studio is a production system, not a game engine. It uses a virtual world as a controllable stage, while screenplay interpretation, actor intent, blocking, continuity, and production scheduling live in the studio layer.

## Layer model

```text
Screenplay / Production UI
          |
          v
AI Director
  - scene breakdown
  - dramatic beats
  - blocking proposal
  - shot plan
          |
          v
FilmStudio Core
  - timeline and sequencing
  - actor registry
  - scene / prop registry
  - command validation
  - state tracking and retries
          |
          v
Platform-neutral Actor Protocol
          |
     +----+-----+
     |          |
     v          v
Second Life   UVW (future)
 Adapter      Adapter
     |          |
     v          v
Virtual actors and stage
          |
          v
Capture / edit / AI post-production
```

## Responsibilities

### Studio Core
- Stable actor IDs and role assignments
- Scene IDs, set layouts, prop IDs, and spatial anchors
- Platform-neutral action vocabulary
- Command IDs, sequence numbers, scheduling, timeouts, and execution status
- Continuity state: actor location, facing, posture, current animation, and scene version
- Production logs and capture metadata

### Platform adapters
- Login and session lifecycle
- Mapping semantic actions to platform capabilities
- Platform-specific animation and object identifiers
- Native event subscriptions and platform error translation
- Capability reporting

### AI Director
- Interpret dramatic intent
- Propose actor blocking and shot plans
- Convert script beats into structured plans
- Revise plans when an action is unsupported

The AI Director must not call platform APIs directly. It submits validated plans to Core.

## Initial implementation choices

- Runtime: .NET 8 / C#
- API: ASP.NET Core Minimal API
- First adapter: Second Life via LibreMetaverse
- Local operation: bind the control API to loopback by default
- Data contracts: versioned JSON
- Future UVW integration: a separate adapter, not a fork of the Director

## MVP milestones

1. **MVP-01 — Single actor:** connect one bot, report health and actor state, execute basic commands.
2. **MVP-02 — Stage anchors:** represent a fixed set and named locations such as sofa, table, and door.
3. **MVP-03 — Multi-actor timeline:** coordinate actors with ordered commands and waits.
4. **MVP-04 — Director input:** convert a scene script into a validated production plan.
5. **MVP-05 — Camera and capture:** add camera cues, recording metadata, and post-production handoff.

## Non-goals for MVP-01

- Building a large 3D world
- Realistic facial animation
- Full-body motion synthesis
- Autonomous pathfinding through arbitrary furniture layouts
- Production-quality final rendering

The first goal is deterministic blocking in a small number of fixed sets. Visual polish can be added in post-production.
