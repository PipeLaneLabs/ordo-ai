import { AxeBuilder } from "@axe-core/playwright";
import { expect, type Page, test } from "@playwright/test";
import { readFileSync } from "node:fs";

async function signIn(page: Page, password = "only-for-the-browser-tests") {
  await page.goto("/");
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
}

async function startDemo(page: Page) {
  await signIn(page);
  await page.getByRole("button", { name: "Free demo run" }).click();
}

/** No screen may break the WCAG A and AA rules that a program can check, or scroll sideways. */
async function expectUsable(page: Page) {
  // Wait for the entrance animations: half-faded text has too little contrast.
  await page.waitForFunction(() =>
    document
      .getAnimations()
      .every((a) => a.effect?.getTiming().iterations === Infinity || a.playState === "finished"),
  );
  const { violations } = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
    .analyze();
  expect(
    violations.map(
      (v) => `${v.id}: ${v.nodes.map((n) => `${n.html} ${n.any[0]?.message}`).join(" ; ")}`,
    ),
  ).toEqual([]);
  const sideways = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(sideways, "pixels wider than the screen").toBeLessThanOrEqual(0);
}

test.beforeEach(async ({ page }) => {
  page.on("pageerror", (error) => {
    throw error;
  });
});

test("a stranger gets no further than the sign-in page", async ({ page }) => {
  await signIn(page, "wrong-password");
  await expect(page.getByRole("alert")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Welcome back" })).toBeVisible();
  await expectUsable(page);
});

test("a person builds something, asks for a change, and takes the result home", async ({
  page,
}) => {
  await startDemo(page);

  // The person reads the code and sends it back once.
  await expect(
    page.getByRole("heading", { name: "The code is ready for your review" }),
  ).toBeVisible();
  await expectUsable(page);
  await page.getByRole("button", { name: "Ask for changes" }).click();
  await page.getByLabel("What should change").fill("Please explain the function better");
  await page.getByRole("button", { name: "Send it back" }).click();
  await expect(page.getByText("Please explain the function better")).toBeVisible();

  // The agents work on it, and the person approves twice.
  await page.getByRole("button", { name: "Approve the code" }).click();
  await page.getByRole("button", { name: "Approve and finish" }).click();
  await expect(page.getByRole("heading", { name: "It’s built." })).toBeVisible();
  await expect(page.getByText(/\d+ tests passed/)).toBeVisible();
  await expectUsable(page);

  await page.getByRole("button", { name: "Read the guide" }).click();
  await expect(page.locator(".page h1")).toBeVisible();

  const [download] = await Promise.all([
    page.waitForEvent("download"),
    page.getByRole("button", { name: "Download" }).click(),
  ]);
  expect(download.suggestedFilename()).toBe("ordo-product.zip");
  expect(
    readFileSync(await download.path())
      .subarray(0, 2)
      .toString(),
  ).toBe("PK");

  // It is still there after a reload, and in the list.
  await page.reload();
  await expect(page.getByRole("heading", { name: "It’s built." })).toBeVisible();
  await page.getByRole("button", { name: "All runs" }).click();
  await expect(page.locator(".run-row").first()).toBeVisible();
  await expectUsable(page);
});

test("the logs show what the model was asked, in a window of their own", async ({ page }) => {
  await startDemo(page);
  await expect(page.getByRole("button", { name: "Approve the code" })).toBeVisible();
  const [logs] = await Promise.all([
    page.waitForEvent("popup"),
    page.getByRole("button", { name: "Logs" }).click(),
  ]);
  const lines = logs.getByRole("list", { name: "Log" }).getByRole("listitem");
  await expect(lines.first()).toBeVisible();
  await expectUsable(logs);

  await logs
    .getByRole("radio", { name: "Tool runs" })
    .or(logs.getByRole("button", { name: "Tool runs" }))
    .first()
    .click();
  await logs.getByLabel("Find in the logs").fill("mypy");
  await expect(lines.first()).toContainText("mypy");
  await logs.getByLabel("Find in the logs").fill("no such thing");
  await expect(logs.getByText("Nothing in the log matches.")).toBeVisible();
});

test("a person can stop a run and sign out", async ({ page }) => {
  await startDemo(page);
  await page.getByRole("button", { name: "Stop" }).click();
  await expect(page.getByRole("button", { name: "Stop" })).toBeHidden();
  await page.getByRole("button", { name: "All runs" }).click();
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page.getByRole("heading", { name: "Welcome back" })).toBeVisible();
});

test("a request needs some words, and each role can have its own model", async ({ page }) => {
  await signIn(page);
  const send = page.getByRole("button", { name: "Start building" });
  await page.getByLabel("Your request").fill("Too short");
  await expect(send).toBeDisabled();
  await page.getByLabel("Your request").fill("Long enough");
  await expect(send).toBeEnabled();
  await page.getByRole("button", { name: "Customize" }).click();
  await expect(page.getByText("This mix has published test results.")).toBeVisible();
  await expectUsable(page);
});
