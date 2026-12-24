'use strict';
const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const {execFileSync}=require('node:child_process');
const {chromium}=require('playwright');
function fixture(empty){return execFileSync('python3',['-c',`from pvpoke_match_record_csv import export_csv
from pvpoke_match_record_report import summarize_owned_export,report_html
import sys
rows=[] if ${empty?'True':'False'} else [dict(battle_id='synthetic-a',source='manual',played_at='2026-12-24',outcome='win'),dict(battle_id='synthetic-b',source='manual',played_at='2026-12-24',outcome='loss'),dict(battle_id='synthetic-c',source='manual',played_at=None,outcome='win')]
sys.stdout.buffer.write(report_html(summarize_owned_export(export_csv(rows))))`],{encoding:'utf8'});}
test('print-ready aggregate at 320/390px and real browser PDF; no external requests',async()=>{
 const exe=process.env.CHROMIUM_PATH||process.env.CHROME_BIN||process.env.STRATEGY_CHROMIUM_PATH;
 const browser=await chromium.launch({headless:true,...(exe?{executablePath:exe}:{})});
 try{for(const empty of [false,true])for(const width of [320,390]){
   const page=await browser.newPage({viewport:{width,height:800}});let network=0;
   try{await page.route('**/*',route=>{network++;return route.abort()});await page.setContent(fixture(empty));
       assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth),true);
       const text=await page.locator('body').innerText();assert(text.includes(empty?'勝率 不明':'勝率 50.0%'));assert(text.includes('確定分母'));assert(text.includes('GM版'));assert(text.includes('未計算'));
       assert.equal(await page.locator('meter').count(),5);
       const pdf=await page.pdf({format:'A4',preferCSSPageSize:true,printBackground:true});assert(pdf.length>1000);assert.equal(pdf.subarray(0,4).toString(),'%PDF');assert.equal(network,0);assert.equal((pdf.toString('latin1').match(/\/Type\s*\/Page\b/g)||[]).length,1,'small report should fit one A4 page');
       if(process.env.MATCH_REPORT_ARTIFACTS){const dir=process.env.MATCH_REPORT_ARTIFACTS;fs.mkdirSync(dir,{recursive:true});const stem=(empty?'empty':'dated')+'-'+width;fs.writeFileSync(path.join(dir,stem+'.pdf'),pdf);await page.screenshot({path:path.join(dir,stem+'.png'),fullPage:true});}
   }finally{await page.close();}
 }}finally{await browser.close();}
});
