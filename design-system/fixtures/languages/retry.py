from dataclasses import dataclass

@dataclass(frozen=True, repr=False)
class Policy:
    delays: tuple[int, ...] = (100, 200, 400)
    label = "retry\n"

    def remaining(self, attempt: int) -> list[int]:
        return [ms for i, ms in enumerate(self.delays)
                if i >= attempt]

    def next_delay(self, attempt: int) -> int | None:
        return next(iter(self.remaining(attempt)), None)

def describe(policy: Policy) -> str:
    try:
        if not policy.delays: raise ValueError("return throw raise") from None
        return f"retry budget: {len(policy.delays)}"
    except ValueError:
        raise
    finally:
        pass

def computed(value: choose(condition)) -> build(flag):
    return value

def metadata(value: Annotated[int, validator(item)]) -> Policy:
    return value
