using FilmStudio.Contracts;

var builder = WebApplication.CreateBuilder(args);

// Local-only by default. Override explicitly when deploying behind a trusted gateway.
builder.WebHost.UseUrls(builder.Configuration["ASPNETCORE_URLS"] ?? "http://127.0.0.1:5080");

var app = builder.Build();

app.MapGet("/health", () => Results.Ok(new
{
    status = "ok",
    service = "AI Virtual Film Studio",
    protocolVersion = "0.1"
}));

app.MapGet("/api/v1/capabilities", () => Results.Ok(new
{
    platform = "not-connected",
    actions = Array.Empty<string>(),
    note = "The Second Life adapter is not connected in this scaffold."
}));

app.MapPost("/api/v1/actors/{actorId}/commands", (string actorId, ActorCommandRequest request) =>
{
    if (string.IsNullOrWhiteSpace(actorId))
        return Results.BadRequest(new { error = "actorId is required" });

    if (string.IsNullOrWhiteSpace(request.Action))
        return Results.BadRequest(new { error = "action is required" });

    var accepted = new
    {
        commandId = string.IsNullOrWhiteSpace(request.CommandId)
            ? Guid.NewGuid().ToString("N")
            : request.CommandId,
        actorId,
        sequence = request.Sequence,
        action = request.Action,
        status = "received",
        note = "Scaffold endpoint only; no virtual-world command has been executed."
    };

    return Results.Accepted(value: accepted);
});

app.Run();

public sealed record ActorCommandRequest(
    string? CommandId,
    long Sequence,
    string Action,
    Dictionary<string, object?>? Parameters);
