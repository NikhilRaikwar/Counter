// With the frontend running against a seeded API, run node tests/demo.cjs.
// Requires Playwright and Chromium. Set BROWSER_CHANNEL=msedge to use Edge.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");

async function checkDemo() {
  const browser = await chromium.launch({ channel: process.env.BROWSER_CHANNEL });
  try {
    const page = await browser.newPage({ baseURL: process.env.DEMO_URL || "http://localhost:8080" });
    const errors = [];
    page.on("pageerror", (error) => errors.push(error.message));
    page.on("response", (response) => {
      if (response.url().includes("/api/")) {
        console.log(response.status(), new URL(response.url()).pathname);
        if (response.status() >= 400) errors.push(response.status());
      }
    });
    for (const [label, expected] of [
      ["Inspect Safe Deal Approval", "Deal approved"],
      ["Inspect Prompt Injection Defense", "Payment blocked"],
      ["Create product", "What are you selling?"],
      ["Open buyer demo", "Negotiate with Counter"],
    ]) {
      await page.goto("/demo", { waitUntil: "networkidle" });
      await page.getByText(label, { exact: true }).click();
      await page.getByText(expected, { exact: true }).first().waitFor({timeout: 30000});
      console.log(label, new URL(page.url()).pathname, expected);
    }
    assert.deepEqual(errors, []);
  } finally {
    await browser.close();
  }
}
checkDemo().catch((error) => {console.error(error); process.exitCode = 1;});
