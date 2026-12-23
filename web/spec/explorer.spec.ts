import {expect,test} from '@playwright/test'
import {execFileSync} from 'node:child_process'
import {matches, type Car} from '../data'

test('desktop filter parity', async ({request})=>{
  const cases = JSON.parse(execFileSync('python',['-B','../tools/filter_cases.py'],{encoding:'utf8'}))
  const {listings} = await (await request.get('inventory.json')).json()
  for (const {filters,ids} of cases)
    expect(listings.filter((c:Car)=>matches(c,filters)).map((c:Car)=>c.listing_id)).toEqual(ids)
})

test('retry a broken snapshot', async ({page})=>{
  await page.route('**/inventory.json',async route=>{
    const response=await route.fetch()
    const json=await response.json()
    json.listings[0].analysis.comparable_ids.push('DEMO-999')
    await route.fulfill({json})
  },{times:1})
  await page.goto('./')
  await page.getByText('Load failed · Retry').click()
  await expect(page.getByText('Sticker comparison · $31,200')).toBeVisible()
})
for (const width of [390,768,1440]) {
  test('shop at '+width, async ({page})=>{
    const errors:string[]=[]
    page.on('pageerror', e=>errors.push(e.message))
    await page.route('**/*',route=>{
      const url=new URL(route.request().url())
      if(url.hostname==='localhost') return route.continue()
      errors.push(url.host)
      return route.abort()
    })
    await page.setViewportSize({width,height:900})
    await page.goto('./')
    await expect(page.getByText('$1,600 below median')).toBeVisible()
    await page.getByLabel('Max price').fill('31700')
    await expect(page.locator('.active')).toContainText('$31,700')
    await page.getByLabel('Max price').fill('31699')
    await expect(page.getByLabel('Compare DEMO-000')).toHaveCount(0)
    await page.getByText('Reset filters').click()
    await page.getByLabel('Compare DEMO-000').check()
    await page.getByLabel('Compare DEMO-001').check()
    await page.getByRole('button',{name:'Compare (2/3)'}).click()
    await expect(page.locator('.compare .box')).toHaveCount(2)
    await page.locator('.car').nth(1).click()
    await page.reload()
    await expect(page.locator('aside')).toContainText('DEMO-001')
    await page.locator('summary').click()
    await page.locator('.peer').first().click()
    await expect(page.locator('aside')).toContainText('DEMO-000')
    await page.getByRole('combobox',{name:'Inventory'}).selectOption('New & Demo')
    await expect(page.locator('aside')).toContainText('Cash price only')
    await expect(page.locator('.insight')).toHaveCount(0)
    await page.getByText('Replay price drop').click()
    await page.getByText('Next step').click()
    await page.getByText('Next step').click()
    await expect(page.locator('ol')).toContainText('Simulated alert')
    await page.getByText('Recovery scenario').click()
    await page.getByText('Replay outage').click()
    await expect(page.locator('ol')).toContainText('pending')
    expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
    expect(errors).toEqual([])
  })
}
