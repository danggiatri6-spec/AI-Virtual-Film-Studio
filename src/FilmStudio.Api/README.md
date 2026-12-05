# FilmStudio API

A local HTTP entry point for the studio controller.

## Run

From the repository root with the .NET 8 SDK installed:

```powershell
dotnet run --project src/FilmStudio.Api
```

The API binds to `http://127.0.0.1:5080` by default.

## Endpoints

- `GET /health` — process health
- `GET /api/v1/capabilities` — currently reports that no platform adapter is connected
- `POST /api/v1/actors/{actorId}/commands` — receives a command-shaped request

**Important:** the command endpoint is currently a scaffold and does not execute actions in Second Life. The next milestone is to connect the validated LibreMetaverse adapter and route commands through FilmStudio Core.
