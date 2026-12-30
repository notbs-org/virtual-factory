// Plays hall.oip in Open Industry Project and tells hall_live.py how the signal lights change.
// Each line of stdin is a time in seconds: it runs the hall until then and answers with [[second, light, value], …].
import { createRequire } from 'node:module'
import readline from 'node:readline'

const { chromium } = createRequire(import.meta.url)('playwright')
const browser = await chromium.launch({ args: ['--enable-unsafe-swiftshader', '--no-proxy-server'] })
const page = await browser.newPage({ viewport: { width: 480, height: 360 } })
page.on('dialog', (dialog) => dialog.accept())
await page.addInitScript(() => {
  localStorage.setItem('oip-web/tutorial-done', '1')
  localStorage.setItem('oip-web/graphics-tier', 'mobile')
})
await page.goto(process.env.SIM_URL ?? 'http://127.0.0.1:5199/app/?hook')
await page.waitForFunction(() => window.__oip?.store?.getState().bundledPackages.length > 0, null, { timeout: 90000 })
await page.locator('[data-testid="project-import"]').setInputFiles(process.env.HALL ?? new URL('hall.oip', import.meta.url).pathname)
await page.waitForFunction(() => window.__oip?.store?.getState().projectName === 'Job shop', null, { timeout: 90000 })
await page.waitForFunction(() => window.__oip?.assetsBusy?.() === false, null, { timeout: 90000 })
await page.evaluate(() => {
  window.__oip.controller.run()
  window.__oip.controller.setPaused(true)
  window.seen = {}
  window.now = 0 // in tenths of a second
})
console.log('[]')
for await (const line of readline.createInterface({ input: process.stdin })) {
  const changes = await page.evaluate(async (until) => {
    const { controller } = window.__oip
    const found = []
    // Every tenth of a second is a minute in the shop.
    while (window.now < Math.round(until * 10)) {
      window.now += 1
      await controller.stepBy({ until: window.now / 10 })
      for (const [light, { value }] of Object.entries(controller.lastFrame.values)) {
        if (window.seen[light] !== value) found.push([window.now / 10, light, value])
        window.seen[light] = value
      }
    }
    return found
  }, Number(line))
  console.log(JSON.stringify(changes))
}
await browser.close()
