// On-demand, offline Takumi renderer. Only the local preview client can reach
// this socket; the native API never fetches document-controlled resources.
import { createRequire } from "node:module";
import { readFileSync } from "node:fs";
import net from "node:net";
import path from "node:path";
import { pathToFileURL } from "node:url";

const MAX_DOCUMENT = 1024 * 1024;
const MAX_REQUEST = 8 * MAX_DOCUMENT;
const MAX_OUTPUT = 32 * MAX_DOCUMENT;
const IDLE_MS = 60_000;
const MAX_JOBS = 256;

function valid(request) {
  return request && typeof request.data === "string" &&
    Buffer.byteLength(request.data) <= MAX_DOCUMENT &&
    ["markdown", "html", "svg"].includes(request.kind) &&
    Number.isInteger(request.width) && request.width >= 1 && request.width <= 1600 &&
    Number.isInteger(request.height) && request.height >= 1 && request.height <= 1600 &&
    (request.kind !== "markdown" ||
      (typeof request.template === "string" && request.template.length <= 8192 &&
        request.template.includes("<!-- DOTFILES_MARKDOWN -->")));
}

// Same render function used by the socket worker and the native benchmark.
export async function createDocumentRenderer(modules, fontPath) {
  const require = createRequire(path.join(modules, "package.json"));
  const { NativeRenderer } = require("./@takumi-rs/core");
  const MarkdownIt = require("./markdown-it");
  const markdown = new MarkdownIt({ html: false });
  const renderer = new NativeRenderer({ cache: { maxBytes: 32 * 1024 * 1024 } });
  await renderer.registerFont({ data: readFileSync(fontPath), generic: "monospace" });
  return async (request, signal) => {
    if (!valid(request)) throw new Error("invalid request");
    const { data, kind, width, height, template } = request;
    const html = kind === "markdown"
      ? template.replace("<!-- DOTFILES_MARKDOWN -->", () => markdown.render(data))
      : data;
    // Registering an additional face changes the native fallback order.
    // Preserve Geist for generic sans-serif text; Mono is for code only.
    const options = { width, height, format: "png", colorScheme: "dark",
      fontFamilies: ["Geist", "Geist Mono"] };
    // Unlike the high-level Takumi JS API, this native interface takes
    // only explicit resource bytes; no filesystem or HTTP resolver is used.
    const needs = await renderer.needs(html, options, [], signal);
    if (needs.images.length || needs.fontFiles.length ||
        needs.missingCharacters.length || needs.unresolvedFamilies.length ||
        needs.ignoredDeclarations.length) {
      throw new Error("unavailable resources, fonts, or unsupported styling");
    }
    const png = await renderer.render(html, options, signal);
    if (png.length > MAX_OUTPUT) throw new Error("render exceeds output limit");
    return png;
  };
}

export function createWorker(renderDocument, {
  idleMs = IDLE_MS, maxJobs = MAX_JOBS, deadlineMs = 1000, watchdogMs = 2500,
} = {}) {
  let completed = 0;
  let active = null;
  let queued = null;
  let idle;
  let retiring = false;

  function retire() {
    if (retiring) return;
    retiring = true;
    clearTimeout(idle);
    server.close();
  }

  function resetIdle() {
    clearTimeout(idle);
    if (!active && !queued) idle = setTimeout(retire, idleMs);
  }

  function reject(socket, message) {
    if (!socket.destroyed) socket.end(Buffer.from("ERR " + message.slice(0, 512)));
  }

  async function run(job) {
    if (job.socket.destroyed) return;
    active = job;
    clearTimeout(idle);
    // Abort canceled native work. A wedged native operation must not strand
    // this worker indefinitely; clients can restart it on the next cache miss.
    const deadline = setTimeout(() => job.abort.abort(), deadlineMs);
    const watchdog = setTimeout(() => process.exit(1), watchdogMs);
    try {
      const signal = job.abort.signal;
      const png = await renderDocument(job.request, signal);
      if (!signal.aborted && !job.socket.destroyed) job.socket.end(png);
    } catch (error) {
      reject(job.socket, error instanceof Error ? error.message : "render failed");
    } finally {
      clearTimeout(deadline);
      clearTimeout(watchdog);
      // A canceled request must terminate even if the native renderer returns
      // without throwing on abort.
      if (job.abort.signal.aborted) job.socket.destroy();
      active = null;
      completed++;
      const next = queued;
      queued = null;
      if (retiring || completed >= maxJobs) {
        if (next) reject(next.socket, "retired worker");
        retire();
      } else if (next && !next.socket.destroyed) void run(next);
      else resetIdle();
    }
  }

  const server = net.createServer(socket => {
    // A client may connect only to check liveness, or be killed mid-request.
    socket.setTimeout(2000, () => socket.destroy());
    const abort = new AbortController();
    let chunks = [];
    let bytes = 0;
    let received = false;
    socket.on("error", () => {});
    socket.on("end", () => abort.abort());
    socket.on("close", () => {
      abort.abort();
      if (queued?.socket === socket) queued = null;
      if (!retiring) resetIdle();
    });
    socket.on("data", chunk => {
      if (received) return socket.destroy();
      bytes += chunk.length;
      if (bytes > MAX_REQUEST) return socket.destroy();
      chunks.push(chunk);
      // JSON escapes document newlines. Exactly one request per connection.
      if (!chunk.includes(10)) return;
      received = true;
      const buffer = Buffer.concat(chunks);
      chunks = [];
      if (buffer.indexOf(10) !== buffer.length - 1) return socket.destroy();
      let request;
      try { request = JSON.parse(buffer.toString("utf8")); }
      catch { return reject(socket, "invalid request"); }
      if (request?.stop === true) {
        socket.end("OK");
        retire();
        active?.abort.abort();
        if (queued) queued.socket.destroy();
        queued = null;
        return;
      }
      if (!valid(request) || retiring) return reject(socket, "invalid or retired worker");
      const job = { socket, request, abort };
      // Keep at most one pending request. Canceled fzf previews disappear from
      // this queue on socket close; independent pickers do not cancel each other.
      if (active) {
        if (queued) return reject(socket, "renderer busy");
        queued = job;
      } else void run(job);
    });
  });
  server.maxConnections = 4;
  server.once("listening", resetIdle);
  return server;
}

if (process.argv[1] && pathToFileURL(process.argv[1]).href === import.meta.url) {
  const [socketPath, modules, fontPath] = process.argv.slice(2);
  const renderDocument = await createDocumentRenderer(modules, fontPath);
  const server = createWorker(renderDocument);
  server.on("error", () => process.exit(1));
  process.umask(0o077);
  server.listen(socketPath);
}
