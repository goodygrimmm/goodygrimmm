const { chromium } = require("playwright");
const { rename, unlink } = require("node:fs/promises");

const projects = [
  { name: "griddle", url: "https://trygriddle.web.app/", expected: /griddle/i },
  { name: "icarus", url: "https://icarusproject.vercel.app/", expected: /icarus/i },
];

async function capture(browser, project) {
  const page = await browser.newPage({ viewport: { width: 1200, height: 675 }, deviceScaleFactor: 1 });
  const path = `assets/${project.name}-site.jpg`;
  const draft = `${path}.tmp`;
  try {
    const response = await page.goto(project.url, { waitUntil: "domcontentloaded", timeout: 25000 });
    if (!response?.ok() || new URL(page.url()).origin !== new URL(project.url).origin) {
      throw new Error("Site is unavailable or redirected off the project hostname.");
    }
    await page.locator("body").waitFor({ state: "visible", timeout: 8000 });
    await page.waitForFunction(
      ({ source }) => {
        const text = document.body?.innerText.trim() ?? "";
        return text.length > 55 && new RegExp(source, "i").test(`${document.title} ${text}`);
      },
      { source: project.expected.source },
      { timeout: 12000 },
    );
    const visibleText = await page.locator("body").innerText();
    if (/^(?:403|404|500)\b|access denied|deployment not found|authentication required|verify you are human/i.test(visibleText.trim())) {
      throw new Error("The public page is an error or access interstitial.");
    }
    await page.evaluate(() => document.fonts.ready);
    await page.screenshot({ path: draft, type: "jpeg", quality: 94, animations: "disabled", timeout: 15000 });
    await rename(draft, path);
    return true;
  } catch (error) {
    await unlink(draft).catch(() => {});
    console.warn(`${project.name}: kept the existing preview. ${error.message}`);
    return false;
  } finally {
    await page.close();
  }
}

(async () => {
  const browser = await chromium.launch();
  try {
    const results = await Promise.all(projects.map(project => capture(browser, project)));
    if (!results.some(Boolean)) throw new Error("Neither public project was available for capture.");
  } finally {
    await browser.close();
  }
})().catch(error => {
  console.error(error.message);
  process.exitCode = 1;
});
