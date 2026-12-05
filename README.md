# AI Virtual Film Studio

An AI-directed virtual production system for staging, performing, and filming scripted scenes with virtual actors (avatars).

## Vision

Turn a screenplay into a reproducible virtual performance:
1. Break a script into scenes, beats, dialogue, and stage directions.
2. Translate dramatic intent into platform-neutral actor commands.
3. Coordinate multiple avatars on a shared timeline.
4. Keep sets, props, actor identities, and spatial relationships consistent.
5. Capture performances for editing and AI-assisted post-production.

## Initial strategy

- **First runtime:** Second Life, controlled locally through LibreMetaverse.
- **Future runtime:** UVW through a separate adapter implementing the same actor protocol.
- **Initial scope:** one actor, one fixed set, a small deterministic action set, and a local HTTP API.
- **Architecture rule:** the Director and production timeline do not depend on Second Life- or UVW-specific APIs.

## Repository layout

```text
docs/                         Architecture and production specifications
src/
  FilmStudio.Contracts/       Platform-neutral commands, events, actor state
  FilmStudio.Core/             Orchestration and runtime abstractions
  FilmStudio.Api/              Local HTTP control surface
  FilmStudio.Adapters.SecondLife/  Second Life integration (LibreMetaverse)
  FilmStudio.Adapters.UVW/         Future UVW integration
tests/
  FilmStudio.Contracts.Tests/
examples/
```

## Development milestones

- [x] Project charter and architecture
- [x] Platform-neutral actor protocol v0.1
- [ ] MVP-01: one Second Life bot controlled through the local API
- [ ] MVP-02: fixed set and spatial anchors
- [ ] MVP-03: synchronized multi-actor timeline
- [ ] MVP-04: AI Director screenplay-to-performance plan
- [ ] MVP-05: camera cues, capture, and post-production handoff

## Requirements

- .NET 8 SDK
- Windows for the initial local Second Life runtime
- A dedicated Second Life bot account

Credentials must be supplied through environment variables or local secret storage. Never commit passwords, tokens, cookies, or session data.

## Status

This repository begins with the architecture and protocol foundation. Platform-specific LibreMetaverse calls will be implemented against the selected library version and verified before being described as working.
