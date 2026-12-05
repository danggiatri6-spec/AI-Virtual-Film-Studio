using FilmStudio.Contracts;

namespace FilmStudio.Core;

public interface IActorAdapter
{
    string PlatformId { get; }
    Task<IReadOnlyDictionary<string, ActorCapabilities>> GetCapabilitiesAsync(CancellationToken cancellationToken);
    Task<ActorCommandResult> ExecuteAsync(ActorCommand command, CancellationToken cancellationToken);
    Task<ActorState?> GetStateAsync(string actorId, CancellationToken cancellationToken);
}
