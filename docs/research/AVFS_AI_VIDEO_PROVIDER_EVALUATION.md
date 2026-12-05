# AVFS AI Video Provider Evaluation (MVP-12.3)

## 1. Candidate Comparison

Evaluated against official provider documentation and AVFS Windows local + Cloud HTTP architecture requirements.

| Criterion | Runway API (`gen4_turbo` / `gen4`) | Luma Dream Machine API (`ray-2`) | Alibaba DashScope Wan (`wan2.1-i2v`) |
| --- | --- | --- | --- |
| **API 开放性** | 开放 REST API (`api.dev.runwayml.com/v1`) | 开放 REST API (`api.lumalabs.ai/dream-machine/v1`) | 开放 REST API (`dashscope.aliyuncs.com/api/v1`) |
| **异步生成** | 支持 (`POST` 返回 `id`，`GET /v1/tasks/{id}` 轮询) | 支持 (`POST /generations`，`GET /generations/{id}`) | 支持 (`X-DashScope-Async: enable`，`GET /tasks/{id}`) |
| **人物参考图** | 官方支持（`promptImage` 作为首帧/主体参考；高阶 `referenceImages` 视模型版本而定） | 官方支持（`keyframes.frame0` / reference modes） | 官方支持（`image_url` / `first_frame`） |
| **多张参考图** | `gen4_turbo` 主端点仅单张 `promptImage`；多参考需 `gen4` References 端点 | 部分支持（多 keyframe / modify 端点） | 部分版本支持多图/首尾帧 |
| **首帧 / 尾帧** | `gen4_turbo` 官方支持首帧（`promptImage`）；尾帧视模型版本而定（标记 `unknown`） | 官方支持 `frame0` 等 keyframe 锚点 | 新版 `wan2.6`/`2.7` 支持 `first_frame` |
| **视频参考** | 需专门 V2V 端点（`gen4_turbo` 标记 `unsupported`） | 官方支持 `/generations/video/modify` | 未在 `wan2.1-i2v` 默认支持（标记 `unknown`） |
| **角色一致性机制** | `seed` + 首帧 `promptImage` 锚定；跨镜头多参考需高阶端点，**不保证 100% 跨镜头一致** | `keyframes` + `generation` ID 串联 | 依赖首帧图 + prompt，无跨镜头身份锁 |
| **时长与分辨率控制** | 支持：`duration` (`5` / `10`)，`ratio` (`1280:720`, `720:1280` 等) | 支持：`duration` (`"5s"` / `"10s"`)，`resolution` (`540p`/`720p`/`1080p`)，`aspect_ratio` | 支持：`duration` (`5`)，`size` (`1280*720` 等) |
| **任务查询与失败状态** | 明确状态：`PENDING`、`THROTTLED`、`RUNNING`、`SUCCEEDED`、`FAILED`、`CANCELLED`，含 `progress` 与 `failure` | 明确状态：`queued`、`dreaming`、`completed`、`failed` (`failure_reason`) | 明确状态：`PENDING`、`RUNNING`、`SUCCEEDED`、`FAILED` (`code`, `message`) |
| **实际使用成本** | API 按秒/Credits 计费（响应不一定直接返回美元成本，需结合用量估算） | 按生成次数/分辨率计费（未在任务响应中直接返回实际美元成本） | 返回 `usage` (`video_count`, `duration`)，需按账号单价折算 |
| **商业使用与限制** | 官方付费 API 允许商业使用，受内容安全与服务条款约束 | 官方 API 允许商业使用，受使用条款约束 | 阿里云百炼商用受平台服务条款与内容审核约束 |
| **Windows 本地调用可行性** | **极高**：纯 HTTPS JSON + Bearer Token，Python 标准库 `urllib.request` 即可调用 | 高：纯 HTTPS JSON + Bearer Token | 高：纯 HTTPS JSON + Bearer Token（国内网络直连延迟低） |

## 2. Selection Decision

- **Selected Primary Real Adapter**: **Runway API (`RunwayVideoGenerationProvider`, default `gen4_turbo`)**.
- **Rationale**:
  1. Cleanest REST task lifecycle (`POST /v1/image_to_video` -> `GET /v1/tasks/{id}` -> `DELETE /v1/tasks/{id}`) with native `progress` fraction and structured `failure` / `failureCode` fields.
  2. Requires zero third-party SDK dependencies on Windows (`urllib.request` only).
  3. Explicit duration (`5` / `10`), aspect ratio (`ratio`), and deterministic `seed` controls align cleanly with `ShotIR` and `JobManager`.

## 3. Verification Status in Current Environment

- **Official Documentation Verified**: Endpoint schema, headers (`Authorization`, `X-Runway-Version`), task states, and parameters verified via official documentation search.
- **Live API Call Status**: **BLOCKED** — `RUNWAYML_API_SECRET` (and all other candidate provider keys) is not configured in this environment.
- **Verification Scope**: Full HTTP adapter lifecycle (submission, auth failure 401, polling, progress, timeout, failure, video download, MP4 validation, `UnifiedAssetRegistry` registration, restart task recovery, and `GenerationAttempt` history) is implemented and verified using local mock HTTP transport tests (`httptest`/mocked `urlopen`), without fabricating any live provider call results.
