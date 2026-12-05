# Production Pipeline

## Target workflow

```text
Screenplay
   -> Scene breakdown
   -> Dramatic beats
   -> Actor / prop blocking
   -> Platform-neutral performance plan
   -> Validation against actor capabilities and set geometry
   -> Timeline execution in virtual world
   -> Capture / edit / AI post-production
   -> Final film
```

## Script breakdown

A scene is decomposed into:
- Scene heading and location
- Participating actors
- Dialogue lines
- Action beats
- Emotional intent (descriptive, not a direct platform command)
- Required props and spatial anchors
- Suggested shots and coverage

## Blocking

Blocking specifies where each actor should be, where they face, and what stage prop or other actor they interact with. Use named anchors wherever possible. Raw coordinates are reserved for adapter-supported operations and calibration.

## Performance plan

The Director emits structured actions against the actor protocol. Every action must be checked against:
1. Actor capability profile
2. Scene and prop registry
3. Current actor state
4. Timeline constraints
5. Safety and execution limits

Unsupported motion should be redesigned as a simpler supported action or deferred to post-production.

## Consistency strategy

- Reuse a small library of fixed sets.
- Assign stable IDs to furniture and stage anchors.
- Keep scene geometry unchanged during a take.
- Record actor and prop state at take start and end.
- Treat post-production as enhancement, not a substitute for spatial continuity.

## Cost strategy

Avoid generative video retries for every shot. First obtain repeatable blocking and performances in the virtual stage; use AI post-production only where the virtual actor cannot provide the required visual quality.
