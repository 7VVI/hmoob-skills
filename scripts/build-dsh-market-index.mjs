#!/usr/bin/env node
/**
 * Build the DeepSeek Harness plugin market index for this repository.
 *
 * Usage:
 *   node scripts/build-dsh-market-index.mjs <40-char-commit-sha> [publishTimestamp]
 *
 * The commit must contain the plugin packages under plugins/deepseek/.
 * `publishTimestamp` is Unix time in seconds; it defaults to now. Icons are
 * inlined as base64 data URLs so the index also works when it is read through
 * a `git+https://...` source, not only through a raw HTTP URL.
 */
import { readFile, writeFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const REPOSITORY_URL = "https://github.com/7VVI/hmoob-skills";
const COMMIT = process.argv[2] ?? "";
const TIMESTAMP = process.argv[3] === undefined ? Math.floor(Date.now() / 1000) : Number(process.argv[3]);

if (!/^[0-9a-f]{40}$/u.test(COMMIT)) {
  console.error("Usage: node scripts/build-dsh-market-index.mjs <40-char-commit-sha> [publishTimestamp]");
  process.exit(2);
}
if (!Number.isInteger(TIMESTAMP) || TIMESTAMP < 0) {
  console.error("publishTimestamp must be a non-negative integer (Unix seconds)");
  process.exit(2);
}

const PLUGINS = [
  {
    directory: "plugins/deepseek/y-ddd-skills",
    keywords: ["DDD", "领域驱动设计", "domain-driven design", "Spring", "JPA", "架构", "code review"],
  },
  {
    directory: "plugins/deepseek/upgrade-impact-docs",
    keywords: ["升级文档", "影响域分析", "release notes", "upgrade guide", "impact analysis", "xlsx", "Markdown"],
  },
  {
    directory: "plugins/deepseek/realtime-data-engineer",
    keywords: ["实时数据工程师", "Flink", "Flink SQL", "实时计算", "DQC", "血缘分析", "realtime data engineering"],
  },
  {
    directory: "plugins/deepseek/springboot-ddd-tdd",
    keywords: ["Spring Boot", "DDD", "TDD", "领域驱动设计", "测试驱动开发", "MyBatis-Plus", "Java", "编码规范"],
  },
];

async function readJson(file) {
  return JSON.parse(await readFile(file, "utf8"));
}

async function readPlugin({ directory, keywords }) {
  const packageDir = path.join(ROOT, directory);
  const manifest = await readJson(path.join(packageDir, "package.json"));
  const en = (await readJson(path.join(packageDir, "locale/en.json"))).meta;
  const zh = (await readJson(path.join(packageDir, "locale/zh.json"))).meta;
  const iconFile = path.join(packageDir, manifest.icon ?? "./icon.svg");
  const iconData = await readFile(iconFile);
  if (iconData.length === 0 || iconData.length > 32 * 1024) {
    throw new Error(`${iconFile}: icon must be between 1 byte and 32 KiB`);
  }
  const author = typeof manifest.author === "string" ? manifest.author : manifest.author?.name;
  return {
    name: manifest.name,
    title: { en: en.title, zh: zh.title },
    description: { en: en.description, zh: zh.description },
    icon: `data:image/svg+xml;base64,${iconData.toString("base64")}`,
    ...(author === undefined ? {} : { author }),
    ...(manifest.homepage === undefined ? {} : { homepage: manifest.homepage }),
    repository: { url: REPOSITORY_URL, directory },
    metadata: { category: "developer-tools", labels: ["skills"], keywords },
    versions: [
      {
        version: manifest.version,
        publishTimestamp: TIMESTAMP,
        source: { type: "git", url: REPOSITORY_URL, commit: COMMIT, path: directory },
        ...(manifest.engines === undefined ? {} : { engines: manifest.engines }),
      },
    ],
  };
}

const index = {
  format: 1,
  title: { en: "Hmoob Skills", zh: "Hmoob 技能市场" },
  description: {
    en: "Plugins for DeepSeek Harness from the hmoob-skills repository.",
    zh: "hmoob-skills 仓库提供的 DeepSeek Harness 插件。",
  },
  metadata: {
    categories: { "developer-tools": { title: { en: "Developer tools", zh: "开发工具" } } },
    labels: { skills: { title: { en: "Skills", zh: "技能" } } },
  },
  plugins: await Promise.all(PLUGINS.map(readPlugin)),
};

const output = path.join(ROOT, "index.json");
await writeFile(output, `${JSON.stringify(index, null, 2)}\n`, "utf8");
console.log(`Wrote ${path.relative(ROOT, output)} (${index.plugins.map(plugin => `${plugin.name}@${plugin.versions[0].version}`).join(", ")})`);
