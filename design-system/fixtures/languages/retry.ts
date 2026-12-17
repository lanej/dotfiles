// The words return, throw, and raise are comments here.
type Result<T> = { ok: true; value: T }
  | { ok: false; reason: string | null };

interface Policy {
  delay(attempt: number): Promise<number>;
}

async function decide(p: Policy, n: number): Promise<Result<number>> {
  try { if (n < 0) throw new Error("return throw raise"); }
  catch (error) { return { ok: false, reason: null }; }
  finally { n += 0; }
  const ms = await p.delay(n);
  if (ms > 0) return { ok: true, value: ms };
  return { ok: false, reason: `retry in ${ms}ms` };
}
function* pause() { yield "return throw raise"; }
for (let i = 0; i < 2; i++) { if (i) break; else continue; }
const labels = { return: "raise", throw: "return" }; labels.throw;
const note = "retry\n";
const retry = (delay: number) => ({ delay, "retry-ms": delay });
