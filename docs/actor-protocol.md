# Actor Protocol v0.1

The protocol is the boundary between FilmStudio Core and every virtual-world adapter. It describes intent, not platform-specific implementation details.

## Command envelope

Every command includes:
- `protocol_version`: currently `0.1`
- `command_id`: unique identifier for idempotency and tracing
- `actor_id`: stable studio actor identifier
- `sequence`: monotonically increasing sequence within the actor stream
- `action`: semantic action name
- `parameters`: action-specific JSON object
- `issued_at`: UTC timestamp
- `execute_at`: optional UTC timestamp for scheduled execution

Example:

```json
{
  "protocol_version": "0.1",
  "command_id": "cmd-000001",
  "actor_id": "actor_alex",
  "sequence": 1,
  "action": "say",
  "parameters": { "text": "I thought you had left." },
  "issued_at": "2026-12-05T00:00:00Z"
}
```

## Initial semantic actions

| Action | Parameters | Meaning |
|---|---|---|
| `move_to` | `anchor_id` or `position` | Move to a named stage anchor or supported coordinate |
| `turn_to` | `target` or `heading` | Face a target or heading |
| `sit` | `target_object_id` | Sit on a named prop |
| `stand` | none | Stand up |
| `play_animation` | `animation_id`, optional `loop` | Play a mapped animation |
| `stop_animation` | `animation_id` | Stop a mapped animation |
| `say` | `text`, optional `channel` | Speak dialogue |
| `look_at` | `target` | Direct attention toward a target |
| `wait` | `duration_ms` | Hold the current performance state |
| `stop` | optional `scope` | Stop current or queued actor activity |

Adapters publish the subset they actually support. Core rejects unsupported actions before dispatch.

## Command result

A result reports:
- `command_id`, `actor_id`, and `sequence`
- `status`: `accepted`, `running`, `succeeded`, `failed`, or `unsupported`
- optional `started_at` and `completed_at`
- optional `error_code` and `error_message`
- optional observed actor state

## Normalized actor state

- Connection status
- Current scene ID
- Position and facing, when available
- Posture
- Active semantic animations
- Last completed sequence
- Adapter-reported capabilities

Unknown values remain unknown. Adapters must not fabricate precision.

## Continuity and spatial anchors

Scenes define stable IDs for props and stage positions:
- `set_living_room`
- `sofa_main`
- `coffee_table`
- `front_door`
- `anchor_sofa_left`
- `anchor_sofa_right`

Scripts reference these IDs, not platform object UUIDs. Each adapter maps studio IDs to platform entities.

## Reliability rules

1. Commands are ordered per actor by sequence.
2. Duplicate command IDs must not execute twice.
3. A timeout is not proof an action failed; query state before retrying non-idempotent actions.
4. Every dispatched command is logged.
5. Platform-specific animation names and UUIDs stay inside adapter configuration.
6. The adapter reports actual capabilities and execution limits.
