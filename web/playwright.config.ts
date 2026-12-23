import {defineConfig} from '@playwright/test'
export default defineConfig({
  testDir: './spec',
  use:{baseURL:'http://localhost:4173/YRadar/'},
  webServer:{command:'npm run preview',url:'http://localhost:4173/YRadar/'},
})
