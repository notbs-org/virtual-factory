// Several lines side by side, each in its own simulator page with its own MQTT topic and speed:
//
//   node tests/lines.mjs 0.5 1 2        lines line1, line2 and line3 at half, normal and double speed
//
// SIM_URL is a development server of Open Industry Project (see README.md). Control: HTTP on
// 127.0.0.1:5300, with /restart?line=1 (Stop and Play), /stop?line=1, /speed?line=1&x=2, /state.
import { createRequire } from 'node:module'
import http from 'node:http'

// require, because import does not look into NODE_PATH, where a global Playwright is
const { chromium } = createRequire(import.meta.url)('playwright')

const url = process.env.SIM_URL ?? 'http://127.0.0.1:5199/app/?hook'
const project = new URL('../line.oip', import.meta.url).pathname
const speeds = process.argv.slice(2).map(Number)
if (!speeds.length || speeds.some((speed) => !(speed > 0))) {
  console.error('Usage: node tests/lines.mjs SPEED...')
  process.exit(2)
}
const browser = await chromium.launch({ args: ['--enable-unsafe-swiftshader', '--no-proxy-server'] })

async function open(topic, speed) {
  // A context each, because the simulator keeps its MQTT settings in the browser's storage.
  const page = await (await browser.newContext({ viewport: { width: 1400, height: 900 } })).newPage()
  page.on('dialog', (dialog) => dialog.accept())
  await page.addInitScript(() => {
    localStorage.setItem('oip-web/tutorial-done', '1')
    localStorage.setItem('oip-web/graphics-tier', 'mobile')
  })
  await page.goto(url)
  await page.waitForFunction(() => window.__oip?.store?.getState().bundledPackages.length > 0, null, { timeout: 90000 })
  await page.locator('[data-testid="project-import"]').setInputFiles(project)
  await page.getByText('Counting eye').first().waitFor({ timeout: 60000 })
  await page.evaluate((mqttTopic) => window.__oip.store.setExternalPlc({ mqttUrl: 'ws://127.0.0.1:9001', mqttTopic, mqtt: true }), topic)
  await page.waitForFunction(() => window.__oip?.controller?.mqttStatus.state === 'connected', null, { timeout: 60000 })
  await page.setViewportSize({ width: 480, height: 360 })
  await page.evaluate((x) => {
    window.__oip.controller.setTimeScale(x)
    window.__oip.controller.run()
  }, speed)
  return page
}

const pages = []
for (const [index, speed] of speeds.entries()) pages.push(await open(`line${index + 1}`, speed))

const state = (page) =>
  page.evaluate(() => {
    const { controller, store } = window.__oip
    const { timeScale, speedActual, running } = store.getState()
    return { running, speed: timeScale, actual: speedActual, time: controller.lastFrame?.simTime }
  })

http
  .createServer(async (request, response) => {
    const { pathname, searchParams } = new URL(request.url, 'http://localhost')
    const page = pages[Number(searchParams.get('line')) - 1]
    try {
      if (pathname === '/restart') {
        await page.evaluate(() => window.__oip.controller.stop())
        await page.waitForTimeout(800)
        await page.evaluate(() => window.__oip.controller.run())
        await page.waitForTimeout(1500)
      } else if (pathname === '/stop') {
        await page.evaluate(() => window.__oip.controller.stop())
      } else if (pathname === '/speed') {
        await page.evaluate((x) => window.__oip.controller.setTimeScale(x), Number(searchParams.get('x')))
      }
      response.end(JSON.stringify(await Promise.all(pages.map(state))))
    } catch (error) {
      response.statusCode = 500
      response.end(String(error))
    }
  })
  .listen(5300, '127.0.0.1', () => console.log('READY'))
