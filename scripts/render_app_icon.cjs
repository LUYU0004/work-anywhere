const fs=require('fs'),path=require('path');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'C:/Program Files/WindowsApps/OpenAI.Codex_26.1120.6357.0_x64__2p2nqsd0c76g0/app/resources/cua_node/bin/node_modules/playwright');
// Renders apps/ios/AppIcon.svg to the 1024×1024 opaque PNG that the Xcode asset catalog uses.
const root=path.resolve(__dirname,'..');
const source=process.argv[2]||path.join(root,'apps/ios/AppIcon.svg');
const target=process.argv[3]||path.join(root,'apps/ios/Working996/Assets.xcassets/AppIcon.appiconset/AppIcon.png');
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.CHROME_PATH||'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
 try{
  const page=await browser.newPage({viewport:{width:1024,height:1024},deviceScaleFactor:1});
  await page.setContent('<!doctype html><style>html,body{margin:0;background:#000}svg{display:block;width:1024px;height:1024px}</style>'+fs.readFileSync(source,'utf8'));
  await page.screenshot({path:target,clip:{x:0,y:0,width:1024,height:1024}});
  console.log('Wrote '+target);
 }finally{await browser.close()}
})().catch(error=>{console.error(error);process.exit(1)});
