namespace FilmStudio.Contracts;

public sealed record ActorCommand(
    string ProtocolVersion,
    string CommandId,
    string ActorId,
    long Sequence,
    string Action,
    Dictionary<string, object?> Parameters,
    DateTimeOffset IssuedAt,
    DateTimeOffset? ExecuteAt = null);

public sealed record ActorCommandResult(
    string CommandId,
    string ActorId,
    long Sequence,
    string Status,
    DateTimeOffset UpdatedAt,
    string? ErrorCode = null,
    string? ErrorMessage = null);

public sealed record ActorCapabilities(
    IReadOnlySet<string> Actions,
    bool SupportsPositionObservation,
    bool SupportsFacingObservation);

public sealed record ActorState(
    string ActorId,
    bool Connected,
    string? SceneId,
    string? Posture,
    IReadOnlyList<string> ActiveAnimations,
    long LastCompletedSequence,
    ActorCapabilities Capabilities);
