# Service architecture

Separate policy from mechanism.

**Decision:** Keep the runtime independent.

See the [runbook](https://example.com/docs).

- Configure `retry_budget` before deployment.
- Retain *context* when reporting failures.

> Implementation details may change.

## Example

```lua
local retries = 3
return retries
```
