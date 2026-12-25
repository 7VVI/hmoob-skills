/**
 * Realtime data engineer bundle for DeepSeek Harness.
 *
 * Registers the skills packaged under `./skills` on the Harness skill registry,
 * so installed projects see them in the session skill catalog. Skill metadata
 * is read from each `SKILL.md`; the body is loaded on demand. The bundle only
 * uses Node built-ins and therefore needs no dependency installation.
 *
 * @module realtime-data-engineer
 */
import { readFile, readdir } from "node:fs/promises";
import { join, sep } from "node:path";
import { fileURLToPath } from "node:url";

const SKILLS_ROOT = fileURLToPath(new URL("./skills/", import.meta.url));
const PROVIDER = "realtime-data-engineer";
const SOURCE = "bundled";
const RANK = 600;

/** Cordis plugin name. */
export const name = "realtime-data-engineer";
/** The skill registry this plugin contributes to. */
export const inject = ["skills"];

/**
 * Parse the flat `key: value` YAML frontmatter used by the packaged skills.
 * Supports quoted scalars and the `|` / `>` block styles; anything else is
 * treated as unavailable rather than guessed at.
 *
 * @param {string} raw - complete SKILL.md text.
 * @returns {{ data: Record<string, string>, body: string } | undefined}
 */
function parseFrontmatter(raw) {
  const text = raw.charCodeAt(0) === 0xfeff ? raw.slice(1) : raw;
  const match = /^---[ \t]*\r?\n([\s\S]*?)\r?\n---[ \t]*(?:\r?\n|$)/.exec(text);
  if (match === null) return undefined;
  return { data: parseBlock(match[1]), body: text.slice(match[0].length) };
}

/**
 * @param {string} block - text between the frontmatter fences.
 * @returns {Record<string, string>}
 */
function parseBlock(block) {
  const data = {};
  let key;
  let literal;
  let lines = [];
  const flush = () => {
    if (key === undefined || literal === undefined) return;
    data[key] = literal ? lines.join("\n").trim() : lines.join(" ").trim();
  };
  for (const line of block.split(/\r?\n/u)) {
    if (literal !== undefined) {
      if (line.trim() === "" || /^\s+\S/u.test(line)) {
        lines.push(line.trim());
        continue;
      }
      flush();
      key = undefined;
      literal = undefined;
      lines = [];
    }
    const pair = /^([A-Za-z0-9_.-]+)[ \t]*:[ \t]*(.*)$/u.exec(line);
    if (pair === null) continue;
    const [, field, value] = pair;
    if (value === "|" || value === ">" || value === "|-" || value === ">-") {
      key = field;
      literal = value.startsWith("|");
      lines = [];
      continue;
    }
    data[field] = unquote(value);
  }
  flush();
  return data;
}

/** @param {string} value */
function unquote(value) {
  const trimmed = value.trim();
  if (trimmed.length < 2) return trimmed;
  const first = trimmed[0];
  if ((first !== "\"" && first !== "'") || trimmed[trimmed.length - 1] !== first) return trimmed;
  const inner = trimmed.slice(1, -1);
  return first === "'" ? inner.replaceAll("''", "'") : inner.replaceAll("\\\"", "\"").replaceAll("\\\\", "\\");
}

function isAbsent(error) {
  return error !== null && typeof error === "object" && (error.code === "ENOENT" || error.code === "ENOTDIR");
}

/**
 * @param {string} directory
 * @param {AbortSignal | undefined} signal
 */
async function readSkill(directory, signal) {
  const path = join(directory, "SKILL.md");
  let raw;
  try {
    raw = await readFile(path, { encoding: "utf8", signal });
  } catch (error) {
    if (signal?.aborted === true) throw error;
    return { kind: "failed", error, persistent: isAbsent(error) };
  }
  try {
    const parsed = parseFrontmatter(raw);
    if (parsed === undefined) throw new Error(`${path} has no YAML frontmatter`);
    const skillName = parsed.data.name;
    const description = parsed.data.description;
    if (!/^[a-z0-9]+(?:-[a-z0-9]+)*$/u.test(skillName ?? "")) {
      throw new Error(`${path} has an invalid skill name`);
    }
    if (typeof description !== "string" || description.length === 0) {
      throw new Error(`${path} has no description`);
    }
    return { kind: "loaded", name: skillName, description, content: parsed.body.trim() };
  } catch (error) {
    return { kind: "failed", error, persistent: true };
  }
}

/**
 * @param {import("@deepseek-ai/cordis").Context} ctx
 */
export function apply(ctx) {
  const reported = new Map();
  function failed(directory, error, persistent) {
    const failure = String(error);
    if (reported.get(directory) !== failure) {
      reported.set(directory, failure);
      ctx.logger.warn(`realtime-data-engineer: skill "${directory}" is unavailable: ${failure}`);
    }
    return { kind: "failed", error, persistent };
  }
  async function load(directory, signal) {
    const outcome = await readSkill(directory, signal);
    return outcome.kind === "failed" ? failed(directory, outcome.error, outcome.persistent) : outcome;
  }

  ctx.skills.registerProvider((control) => ({
    name: PROVIDER,
    async list(options) {
      let entries;
      try {
        entries = await readdir(SKILLS_ROOT, { withFileTypes: true, encoding: "utf8" });
      } catch (error) {
        ctx.logger.warn(`realtime-data-engineer: skills root "${SKILLS_ROOT}" is unavailable: ${String(error)}`);
        return { candidates: [], complete: false };
      }
      const candidates = [];
      let complete = true;
      for (const entry of entries.sort((left, right) => left.name.localeCompare(right.name))) {
        options.signal?.throwIfAborted();
        if (!entry.isDirectory()) continue;
        const directory = join(SKILLS_ROOT, entry.name);
        const loaded = await load(directory, options.signal);
        if (loaded.kind === "failed") {
          if (!loaded.persistent) complete = false;
          continue;
        }
        candidates.push({
          name: loaded.name,
          description: loaded.description,
          invocation: { modelInvocable: true, userInvocable: true },
          provider: PROVIDER,
          source: SOURCE,
          rank: RANK,
          path: join(directory, "SKILL.md"),
          resourceBase: { kind: "directory", path: directory.split(sep).join("/") },
          locator: { directory },
        });
      }
      return { candidates, complete };
    },
    async get(candidate, options) {
      const { rank: _rank, locator, ...summary } = candidate;
      const loaded = await load(locator.directory, options.signal);
      if (loaded.kind === "failed") {
        if (!loaded.persistent) throw loaded.error;
        control.invalidate();
        return undefined;
      }
      if (loaded.name !== candidate.name) {
        control.invalidate();
        return undefined;
      }
      return { ...summary, description: loaded.description, content: loaded.content };
    },
  }));
}
