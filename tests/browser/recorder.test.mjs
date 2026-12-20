import assert from "node:assert/strict"
import { spawn, execFileSync } from "node:child_process"
import { once } from "node:events"
import { mkdtemp, readFile, writeFile, rm } from "node:fs/promises"
import { tmpdir } from "node:os"
import { join } from "node:path"
import { createInterface } from "node:readline"
import { test } from "node:test"
import { chromium } from "playwright"
import { AxeBuilder } from "@axe-core/playwright"

async function accessibility(page) {
  const { violations } = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
    .analyze()
  assert.deepEqual(
    violations.map(({ id, nodes }) => [id, nodes.map((n) => n.target)]),
    [],
  )
}

test(
  "bilingual local record, review, save, inspect, discard and failure flow",
  { timeout: 70000 },
  async (t) => {
    const dir = await mkdtemp(join(tmpdir(), "recording-"))
    const project = join(dir, "cell")
    const proc = spawn("birch", ["demo", "--no-browser", "--lang", "de", "--project", project], {
      stdio: ["ignore", "pipe", "inherit"],
    })
    const exited = once(proc, "exit")
    t.after(async () => {
      proc.kill("SIGTERM")
      await exited
      await rm(dir, { force: true, recursive: true })
    })
    const lines = createInterface({ input: proc.stdout })
    const [url] = await Promise.race([
      once(lines, "line"),
      exited.then(() => {
        throw Error("local server did not start")
      }),
    ])
    const browser = await chromium.launch({ channel: process.env.PLAYWRIGHT_CHANNEL || undefined })
    t.after(() => browser.close())
    const context = await browser.newContext({ viewport: { width: 1366, height: 880 } })
    const page = await context.newPage()
    const errors = []
    page.on("pageerror", (e) => errors.push(e.message))
    page.on("request", (req) => {
      if (!req.url().startsWith(new URL(url).origin + "/") && !req.url().startsWith("data:"))
        errors.push("Unexpected network request")
    })
    page.setDefaultTimeout(4000)
    await page.goto(url)
    const button = (name) => page.getByRole("button", { name, exact: true })
    const click = async (name) => button(name).click()
    const fit = async (width) => {
      await page.setViewportSize({ width, height: 820 })
      await page.evaluate(() => document.fonts.ready)
      assert.ok(
        await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
        "page exceeds " + width + " px",
      )
    }
    const shown = async (query, options = {}) =>
      page.getByText(query, { exact: false }).filter({ visible: true }).first().waitFor(options)
    await shown("Steckverbinder umsetzen")
    await page.evaluate(() => document.fonts.ready)
    const brand = await page.evaluate(() => ({
      font: getComputedStyle(document.body).fontFamily.split(",")[0].trim(),
      wordmark: document.querySelector("footer img").getBoundingClientRect().height,
      margin: document.querySelector(".identity").getBoundingClientRect().left,
      edge: getComputedStyle(document.querySelector("figure")).borderTopLeftRadius,
      canvas: getComputedStyle(document.body).backgroundColor,
    }))
    assert.deepEqual(brand, {
      font: "Inter",
      wordmark: 13,
      margin: 40,
      edge: "0px",
      canvas: "rgb(255, 255, 255)",
    })
    assert.equal(await page.locator("header img[src*=lockup]").count(), 0)
    await click("Simulationslabor · Projektanzeige anpassen")
    await page.getByLabel("Anzeigename").fill("Montage Nord")
    await page.getByLabel("Eigenes Logo").setInputFiles({
      name: "local.png",
      mimeType: "image/png",
      buffer: await page.locator("#cameras img:visible").first().screenshot(),
    })
    await click("Übernehmen")
    await shown("Montage Nord")
    await page.reload()
    await shown("Montage Nord")
    await page.locator("header img:visible").waitFor()
    assert.ok(!page.url().includes("key="))
    await click("Vergrößern Handgelenk")
    await click("Schließen")
    await accessibility(page)
    await fit(360)
    assert.equal(
      await page.locator(".identity").evaluate((n) => n.getBoundingClientRect().left),
      20,
    )
    await click("Aufnahme starten")
    await button("Aufnahme stoppen").waitFor()
    assert.ok(await button("Episoden 0").isDisabled())
    await fit(1280)
    await shown("Signalprüfung bestanden", { timeout: 16000 })
    await shown("Greiferschluss bei 2,69 s.")
    await page.getByLabel("Notiz").fill("A/B <check>")
    await click("EN · English")
    assert.equal(await page.getByLabel("Note").inputValue(), "A/B <check>")
    await shown("Start position")
    await fit(360)
    await accessibility(page)
    await click("Save episode")
    await click("Episodes 1")
    await page.getByText("A/B <check>", { exact: true }).waitFor()
    const range = page.getByRole("slider")
    await range.press("End")
    await shown("00:09.5 / 00:09.5")
    await page.locator("#detail img:visible").first().waitFor()
    await fit(320)
    await fit(1024)
    await click("Coverage")
    await shown("Missing variants")
    await shown("Rear left")
    await shown("Unseen combinations to review")
    await accessibility(page)
    await click("Record")
    for (const [name, decision, id] of [
      ["Mark failed", "failed", "000002"],
      ["Discard", "discard", "000003"],
    ]) {
      await click("Start recording")
      await click("Stop recording")
      await shown("Review needed before export")
      await shown("No gripper closing event")
      await click(name)
      if (name === "Discard") {
        await click("Cancel")
        await click(name)
        await page.getByRole("dialog").getByRole("button", { name, exact: true }).click()
      }
      await button("Episodes " + Number(id)).waitFor()
      const record = JSON.parse(
        await readFile(join(project, "evidence", "episodes", id, "decision.json"), "utf8"),
      )
      assert.equal(record.decision, decision)
      assert.equal(record.exportable, false)
    }
    await page.reload()
    await click("Episodes 3")
    await page.locator("#takes button").last().click()
    await shown("A/B <check>")
    await page.locator("#takes button").first().click()
    await click("Record")
    await button("Start recording").waitFor()
    assert.deepEqual(errors, [])
  },
)

test(
  "time evidence missing on a real pipe allows diagnostic data only",
  { timeout: 22000 },
  async (t) => {
    const dir = await mkdtemp(join(tmpdir(), "clock-"))
    const project = join(dir, "project"),
      profile = join(dir, "signals.json")
    const vec = { names: ["slide"], units: ["m"], hz: 20 }
    await writeFile(
      profile,
      JSON.stringify({
        task: "Data check",
        robot: "Offline test",
        method: "leader",
        clock: "shared",
        sync_ms: 10,
        state: vec,
        action: vec,
        action_kind: "command",
        min_duration_s: 0.1,
      }),
    )
    execFileSync("birch", [
      "project",
      "init",
      project,
      "--id",
      "pilot",
      "--goal",
      "Test clocks",
      "--lang",
      "de",
    ])
    const proc = spawn("birch", ["observe", project, profile, "--stdin", "--no-browser"], {
      stdio: ["pipe", "pipe", "inherit"],
    })
    const exited = once(proc, "exit")
    let i = 0
    const interval = setInterval(() => {
      i++
      for (const stream of ["state", "action"])
        proc.stdin.write(JSON.stringify({ stream, t_ns: i * 50000000, values: [i / 100] }) + "\n")
    }, 50)
    t.after(async () => {
      clearInterval(interval)
      proc.kill("SIGTERM")
      await exited
      await rm(dir, { force: true, recursive: true })
    })
    const lines = createInterface({ input: proc.stdout })
    const [url] = await Promise.race([
      once(lines, "line"),
      exited.then(() => {
        throw Error("local server did not start")
      }),
    ])
    const browser = await chromium.launch({ channel: process.env.PLAYWRIGHT_CHANNEL || undefined })
    t.after(() => browser.close())
    const page = await (
      await browser.newContext({ viewport: { width: 360, height: 760 } })
    ).newPage()
    page.setDefaultTimeout(3500)
    await page.goto(url)
    const button = (name) => page.getByRole("button", { name, exact: true })
    await page.locator("#clockGate").getByText("Nur Diagnose", { exact: true }).waitFor()
    assert.equal(await page.locator("#skew").textContent(), "Ungeprüft")
    await accessibility(page)
    await button("Diagnose aufnehmen").click()
    await button("Aufnahme stoppen").waitFor()
    await button("Aufnahme stoppen").click()
    await page
      .locator("#reviewText")
      .getByText(/Referenzereignisse/)
      .waitFor()
    await button("Episode speichern").click()
    await button("Episoden 1").waitFor()
    const record = JSON.parse(
      await readFile(join(project, "evidence", "episodes", "000001", "decision.json"), "utf8"),
    )
    assert.equal(record.diagnostic, true)
    assert.equal(record.exportable, false)
    assert.ok(record.audit.blockers.includes("clock_evidence_missing"))
  },
)
