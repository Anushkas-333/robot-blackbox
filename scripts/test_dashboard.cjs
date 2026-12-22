const { chromium }=require('playwright');
const path=require('path');
const {pathToFileURL}=require('url');
(async()=>{
 const browser=await chromium.launch({headless:true,executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',args:['--disable-gpu']});
 try{
  const page=await browser.newPage({viewport:{width:1300,height:820}});
  const errors=[];page.on('pageerror',e=>errors.push(e.message));
  await page.goto(pathToFileURL(path.resolve('results/board/demo_dashboard.html')).href);
  if(await page.locator('#total').innerText()!=='24')throw Error('Expected 24 host clips');
  if(!await page.locator('#plot').evaluate(canvas=>canvas.width>500))throw Error('Waveform canvas missing');
  await page.locator('#sort').selectOption('score');
  await page.locator('#items button').first().click();
  const download=page.waitForEvent('download');
  await page.locator('#export').click();await download;
  if(errors.length)throw Error(errors.join('; '));
  await page.screenshot({path:'results/board/dashboard-preview.png',fullPage:true});
  console.log('Dashboard: 24 records, sorting, waveform canvas and CSV export PASS');
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exit(1)});
