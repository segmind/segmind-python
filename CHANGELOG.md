# Changelog

All notable changes to the Segmind Python SDK are documented here.

## 1.6.0 — 2026-11-30

### Added

- **Decision models.** `decide()`, `decide_sync()` and `submit_decision()` ask a
  decision model typed questions about a `state` and return a `DecisionResponse`.
  - `segmind.decisions` builds the four question types: `noul` (yes/no),
    `choice`, `score` and `box`.
  - `DecisionResponse` carries the normalised `answers`, the vendor's `raw`
    answer, `usage`, the `cost` charged and the model's `latency_ms`.
  - `probability()`, `choice()`, `score()` and `box()` read an answer, and return
    `None` for a refused or errored one, never `0`.
  - `decide()` is async (v2) like `run` and `chat`; `decide_sync()` is one
    blocking `/v1` call, which suits a model that answers in about a second.

## 1.5.2 — 2026-11-24

### Fixed

- **`files.upload()` accepts only the types the asset library accepts.** The SDK's
  list differed from the server's in both directions.
  - Added: `.wav`, `.ogg`, `.flac`, `.aac`, `.m4a` and `.avif`.
  - `.wmv` and `.flv` work: they are sent as `video/wmv` and `video/flv`, the types
    the library takes. 1.5.1 sent types it refuses.
  - Removed: `.svg`, `.svgz`, `.ico`, `.apng`, `.heif`, `.heic`, `.xbm`, `.aiff`,
    `.wma`, `.au`, `.mpeg` and `.mpg`. The library refuses them, so in 1.5.1 they
    failed with a 400. They now raise `ValueError` before anything is sent.

## 1.5.1 — 2026-11-18

### Changed

- **`files.upload()` streams each file from disk instead of reading it into
  memory.** A file used to be read whole, base64-encoded and posted as JSON,
  which held about twice its size in memory. Now each file is presigned on the
  asset library at `https://platform-api.segmind.com`, PUT straight to storage
  a megabyte at a time, then confirmed. The return value is unchanged:
  `{"message": ..., "file_urls": [...]}`, with permanent URLs in your asset library.
  - Files are stored as they are. The old route re-encoded images on the server.
  - `.mov`, `.avi` and `.mkv` uploads now work; the old route refused them.
  - A refused file raises `SegmindError` with the HTTP status. In a list, the
    files before the one that failed stay uploaded.
  - `Files.STORAGE_BASE_URL` is replaced by `Files.ASSETS_BASE_URL`.

## 1.5.0 — 2026-11-17

### Added

- **`generations.history()` filters by source and by key.**
  - `initiator`: one source or a list, such as `["API", "API_V2"]`, in either
    spelling (`API_V2` or `API-V2`). An unknown source is refused with a 400.
  - `key_suffix`: the last 6 characters of an API key, which is the `key_mask`
    on each row. The full key is never sent, because a URL ends up in access logs.
  - Both are keyword arguments at the end, so existing positional calls still work.
- **`webhooks.test(webhook_id)`** sends a `WEBHOOK_TEST` delivery, and
  **`webhooks.resend(delivery_id)`** sends a past delivery's payload again, by its
  `id` from `logs()`. Each sends a real delivery, in the background after the call
  returns.

### Fixed

- **`webhooks.logs()` is annotated as the list it always returned,**
  `List[Dict[str, Any]]`, not a dictionary. Nothing changes at runtime.

## 1.4.0 — 2026-11-06

### Added

- **The gateway's model catalog, at `https://api.segmind.com/models`.**
  - `models.list()` with any keyword argument returns one page:
    `{"models", "total", "limit", "offset", "has_more"}`, 50 models by default.
    It takes `q`, `sort`, `category`, `modality`, `input`, `output`, `provider`,
    `slugs`, `operations`, `features`, `min_popularity`,
    `min_category_percentile`, `min_cost`, `max_cost`, `max_latency`, `is_new`,
    `created_after`, `include_coming_soon`, `facets`, `limit` and `offset`.
  - `models.list_all(**filters)` reads every page.
  - `models.get(slug)` returns one model with its `parameters_schema`.
  - Catalog entries don't carry registry fields such as `is_visible` or
    `is_depreciated`. Hidden, deprecated and private models are not listed.

### Deprecated

- **`models.list()` with no arguments.** It works as before, calling the Spot
  registry and returning every model under `"Inference Model Information List"`,
  and now emits a `FutureWarning`. From 2.0 it will return a catalog page. Pass
  any argument, such as `limit=50`, or use `list_all()`.

### Fixed

- **The SDK now imports on Python 3.8.** The package declares support for 3.8, so
  pip installed it there, but `list[str]`-style annotations raised `TypeError` on
  `import segmind`. They now use `typing.List` and `typing.Dict`, and CI tests 3.8.

## 1.3.1 — 2026-10-29

### Fixed

- **`webhooks.delete()` now deactivates the webhook.** It sent `GET /inactive`,
  which the server answers by listing your webhooks, so nothing was ever
  deactivated. It now sends `DELETE`.
- **`webhooks.update()` now changes the webhook's URL.** It sent `POST /update`,
  which the server treats as `add`: it registered a second webhook (or
  returned 409) while the old URL kept receiving events. It now sends `PUT`,
  which keeps the webhook's id and signing secret. The server cannot change
  event types in place, so `event_types` is now optional and ignored, with a
  `UserWarning` when passed; to change event types, `delete()` and `add()`.
  Check `webhooks.get()` for registrations an earlier `update()` left behind.
- **The API key goes only to Segmind hosts.** Every request carried
  `x-api-key`, including requests to URLs taken from a response (a v2
  `status_url` / `response_url`, a PixelFlow `poll_url`) or passed in as
  `workflow_url`. The key is now dropped from any request whose host is
  neither the client's base host nor an https `*.segmind.com` host.

## 1.3.0 — 2026-09-23

### Added

- `generations.list()` rows now carry `status`, `credits_deduction` (cost in
  USD), `latency_ms`, `prompt` and the full input `parameters` (server-side
  change; no SDK upgrade needed to see them). Read them with `.get()` — older
  servers omit the keys.
- `generations.history()` — requests with cost, inputs and outcome, failures
  included (a multi-output request repeats once per output; de-duplicate on
  `request_id` before summing cost). Filters: date window (max 31 days), `model_name`,
  `status`, `user_id`/`user_email`; sortable by cost.
- `generations.get(request_id)` — one of your own requests by id, of any age.

### Docs

- **Structured outputs.** Every chat model now honours an OpenAI-style
  `response_format`, which the SDK already forwards verbatim — no code change
  was needed. Documented the `response_format=` kwarg with
  `ChatResponse.json()` in the README, examples and quickstart, along with the
  three rules that decide whether the call succeeds: Claude accepts
  `json_schema` only, `json_object` requires the word "json" in the messages on
  OpenAI and DeepSeek, and `.json()` raises `SegmindError` when the reply was
  not JSON.

## 1.2.0 — 2026-08-27

### Fixed

- **PixelFlows polling no longer crashes.** In 1.1.0 every polling path raised
  `AttributeError` from two attributes that were never defined:
  `pixelflows.run(...)` with the default `poll=True` submitted the workflow
  (and billed it) then crashed on the first status check, and
  `get_status()` / `poll()` crashed on any `poll_id`. Only
  `run(..., poll=False)` worked. All paths now poll correctly.

### Added

- `generations.list(user_id=...)` — filter generation history by the user who
  made the request. Inside a team, any member of that team may be requested;
  outside one, only your own user id is accepted. Rows now also carry `user_id`
  and `user_email`.

### Docs

- Every example rewritten to lead with the default `run()` verb and use live
  model slugs — the previous examples referenced four retired models,
  including the quickstart. All headline snippets are verified against the
  production API.

## 1.1.0 — ⚠️ BREAKING

This release redefines the inference verbs to make **async the default** and
adds a normalized **LLM chat** surface. Adoption was effectively zero, so the
verb flip ships without a deprecation cycle.

> 📖 **Docs:** [Python SDK guide](https://docs.segmind.com/docs/sdks/python) ·
> [v2 async API reference](https://docs.segmind.com/docs/serverless-api/async-inference)

### Breaking — verb redefinition (SEG-354)

| Verb | 1.1.0 behavior | Was (≤1.0.x) |
| --- | --- | --- |
| `run(slug, **params)` | **async** — v2 queue-backed, submit + poll until done; returns the result `dict` | sync v1, returned `httpx.Response` |
| `run_sync(slug, **params)` | **sync** — single blocking `POST /v1/{slug}`; returns `httpx.Response` | _new_ (this is the old `run`) |
| `run_async(slug, **params)` | **removed** — no alias; raises `AttributeError` / `ImportError` | the old async one-shot |
| `submit_async(slug, **params)` | unchanged — returns `AsyncJob` (`.wait/.status/.result`) | unchanged |
| `stream(...)` | raises `NotImplementedError` (gateway has no SSE yet) | silently returned `None` |

**Migration:**

```python
# 1.0.x  ->  1.1.0
segmind.run(slug, ...)          # sync image/etc.   ->  segmind.run_sync(slug, ...)
segmind.run_async(slug, ...)    # async one-shot     ->  segmind.run(slug, ...)
segmind.submit_async(slug, ...) # unchanged
```

`run` (async) inherits the 600s `job.wait` default. For **long / video**
models the documented path is `submit_async()` + `job.wait(timeout=…)`, not
`run`. All model params — including any literally named `timeout` / `interval`
— are still forwarded verbatim to the model body (SEG-339).

### Added — LLM chat surface + output normalization (SEG-344)

The gateway returns each provider's raw native JSON in three incompatible
shapes (OpenAI `choices[0].message.content`, Anthropic `content[0].text`,
Gemini `candidates[0].content.parts[0].text`). The new chat surface hides that:

- `chat(slug, *, messages=[...] | prompt=..., **opts)` → `ChatResponse` — **async** (mirrors `run`).
- `chat_sync(...)` → `ChatResponse` — sync single `POST /v1`.
- `submit_chat(...)` → `AsyncChatJob` (`.wait/.status/.result/.request_id`).
- `ChatResponse`: `.text` (provider-normalized), `.json()` (parse JSON-mode output), `.usage`, `.finish_reason`, `.tool_calls` (empty until the gateway forwards `tools`), `.raw` (always the native body).
- `image_url(url | local_path)` — builds an OpenAI image content-part; local paths are base64-encoded into a `data:` URI (recommended over URL, whose fetch path 400s on some hosts).
- The v2 async `output` is a **stringified** copy of the provider JSON; the async chat path `json.loads`-es it before normalizing.
- `stream=` kwarg reserved on `chat()`; raises `NotImplementedError` until the gateway grows SSE.

100% additive apart from the verb rename above.

## 1.0.2

- Export `SegmindError` at the top level; version-driven User-Agent; isolate
  `run_async` kwargs so model params named `timeout`/`interval` aren't shadowed
  (SEG-339/337/338).

## 1.0.1

- `X-Initiator: SDK-PY` header so SDK traffic is attributable in spotdb (SEG-319).

## 1.0.0

- Initial release: `run`, PixelFlows, webhooks, file upload, generations,
  models, finetune, plus the v2 async helpers (`submit_async`, `run_async`).
