# Service architecture

Separate policy from mechanism.

**Decision:** Keep the runtime independent.

See the [runbook](https://example.com/docs).

## Release checklist

- Verify the release inputs.
- [x] Configure `retry_budget` before deployment.
- [ ] Retain *context* when reporting failures.

| Service | Evidence |
| --- | --- |
| API | Current |

> Implementation details may change.

```lua
local retries = 3
return retries
```
