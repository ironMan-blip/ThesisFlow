// Temporary: screenshots every page per role. Deleted after the redesign pass.
import { chromium } from "playwright";
import { readFileSync, mkdirSync } from "fs";

const env = Object.fromEntries(readFileSync("../.env", "utf8").split("\n").filter((l) => l.includes("=")).map((l) => [l.slice(0, l.indexOf("=")), l.slice(l.indexOf("=") + 1).trim()]));
const out = process.argv[2];
const width = Number(process.argv[3] || 1440);
mkdirSync(out, { recursive: true });
const users = [
  ["student", "10000001", env.SEED_PASSWORD],
  ["faculty", "20000001", env.SEED_PASSWORD],
  ["coord", env.ADMIN_ID_NUMBER, env.ADMIN_PASSWORD],
];
const base = "http://localhost:5174";
const browser = await chromium.launch();
{
  const p = await browser.newPage({ viewport: { width, height: 900 } });
  await p.goto(base + "/login");
  await p.waitForTimeout(800);
  await p.screenshot({ path: `${out}/login.png`, fullPage: true });
  await p.close();
}
for (const [name, id, pw] of users) {
  const ctx = await browser.newContext({ viewport: { width, height: 900 } });
  const p = await ctx.newPage();
  await p.goto(base + "/login");
  await p.getByLabel(/ID number/i).fill(id);
  await p.getByLabel(/^Password/i).first().fill(pw);
  await p.getByRole("button", { name: /log in|sign in/i }).click();

  await p.waitForURL((u) => !u.pathname.startsWith("/login"), { timeout: 10000 });
  await p.waitForTimeout(1200);
  const links = await p.$$eval('nav[aria-label="Main"] a', (as) => as.map((a) => a.getAttribute("href")));
  for (const href of links) {
    await p.goto(base + href);
    await p.waitForTimeout(1500);
    await p.screenshot({ path: `${out}/${name}${href.replaceAll("/", "_") || "_home"}.png`, fullPage: true });
  }
  await ctx.close();
}
await browser.close();
