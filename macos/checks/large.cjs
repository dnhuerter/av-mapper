const {chromium}=require('playwright'),path=require('path'), {pathToFileURL}=require('url'),assert=require('assert');
(async()=>{
const browser=await chromium.launch({executablePath:process.env.CHROME||'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',headless:true,args:['--disable-gpu','--disable-background-networking']});
try {
const page=await browser.newPage({viewport:{width:1200,height:780},offline:true});
const errors=[];page.on('pageerror',e=>{errors.push(e.message);console.log(e.stack)});
page.setDefaultTimeout(2500);await page.goto(pathToFileURL(path.resolve('web/index.html')).href);
await page.evaluate(()=>document.fonts.ready);
const measure=async(mode='dated')=>page.evaluate(mode=>{
 const timeline=Array.from({length:1000},(_,i)=>({name:'Take '+(i+1)+'.wav',date:mode==='dated'?new Date(Date.UTC(2026,0,1+Math.floor(i/3))).toISOString().slice(0,10):mode==='day'?'2026-03-01':'',kind:'Studio',row:i,seconds:60+i%500}));
 const rows=timeline.map((t,i)=>({...t,name:'Recording '+(i+1),code:'',status:'Audio only',files:[t.name],count:1}));
 const t=performance.now();
 window.accept('data',{title:'Field notes',tracks:1000,docs:7,stamp:'01 Dec 2026',indexed:true,unknown:0,types:[],rows,timeline});
 const rail=document.querySelector('.rail');
 return {width:rail.scrollWidth,nodes:rail.querySelectorAll('*').length,items:rail.querySelectorAll('.moment').length,layout:Math.round(performance.now()-t)};
},mode);
const stats=await measure();
console.log(stats);
await page.waitForTimeout(330);
await page.screenshot({path:'checks/large.png'});
assert(stats.width<=1201&&stats.items<=5);
const moments=page.locator('.moment');
const latest=page.locator('.latest');
await latest.hover();
assert.equal(await page.locator('#legend').textContent(),'Take 1000.wav');
await latest.click();
assert.equal(await page.locator('#episodeTitle').textContent(),'Recording 1000');
for(let i=0;i<15;i++)await page.keyboard.press('ArrowLeft');
assert.equal(await page.locator('#episodeTitle').textContent(),'Recording 985');
await page.keyboard.press('Escape');
assert.equal(await moments.count(),stats.items);
await page.locator('.episode-row').nth(335).click();
assert.equal(await page.locator('#heads [aria-current] b').textContent(),'Take 336.wav');
await page.keyboard.press('Escape');
for(const mode of ['dated','day','undated']){
 await measure(mode);
 let depth=0;
 while(await page.locator('.period').count()){
   assert(await moments.count()<=5);
   await page.locator('.period').first().click();
   assert(await page.locator('.episode-row:visible').count()<1000);
   assert(++depth<8);
 }
 assert(await moments.count()<=12);
 await moments.first().click();
 assert.equal(await page.locator('#episodeTitle').textContent(),'Recording 1');
 await page.keyboard.press('Escape');
 for(let i=0;i<depth;i++)await page.locator('.range-nav button').click();
 assert.equal(await page.locator('.range-nav').count(),0);
 assert.equal(await page.locator('.episode-row:visible').count(),1000);
 console.log(mode,depth,'levels OK');
}
// Document-only episodes come first in the data and fold below the recordings.
await page.evaluate(()=>{
 const paper=n=>({name:'Script '+n,code:'S1E'+n,kind:'episode',status:'Documents only',files:[],count:0,seconds:0,date:''});
 const rows=[paper(1),paper(2),...['Harbour 1','Harbour 2'].map(name=>({name,code:'',kind:'folder',status:'7 recordings',files:[],count:7,seconds:4200,date:''}))];
 const timeline=Array.from({length:14},(_,i)=>({id:String(i),name:'Track '+i+'.wav',date:'',code:'',kind:'',row:i<7?2:3,seconds:600}));
 window.harbour={title:'Harbour tapes',tracks:14,docs:2,stamp:'01 Dec 2026',indexed:false,unknown:0,types:[],rows,timeline};
 window.accept('data',window.harbour);
});
const visible=()=>page.locator('.episode-row:visible').evaluateAll(l=>l.map(r=>r.children[0].textContent+' '+r.children[1].textContent));
assert.deepEqual(await visible(),['01 Harbour 1','02 Harbour 2']);
assert.equal(await page.locator('#total').textContent(),'2 folders.');
assert(await page.locator('#basis').isVisible());
// Numbered files without a date are no timeline.
assert(await page.locator('#plot').isHidden());
// Every moment up to the finished project says where it stands and what can be done.
for(const [name,state,text,button] of [
 ['new',{available:true},'Based on file names. Transcripts are next.',''],
 ['alone',{available:false},'Based on file names. No transcripts yet.',''],
 ['starting',{available:true,active:true},'The transcription is starting.','Stop'],
 ['running',{available:true,active:true,done:5,total:14},'Transcribing 5 of 14. Until then, the list is based on file names.','Stop'],
 ['guess',{available:true,active:true,done:0,total:14,seconds:125000},'Transcribing 0 of 14 (~0%), about 4 h left, first guess. Until then, the list is based on file names.','Stop'],
 ['measured',{available:true,active:true,done:5,total:14,seconds:125000,heard:98000,speed:10},'Transcribing 5 of 14 (~78%), about 45 min left. Until then, the list is based on file names.','Stop'],
 ['drive',{available:true,active:true,done:5,total:14,seconds:0,heard:50000,speed:10},'Transcribing 5 of 14 (~36%), about 2.5 h left. Until then, the list is based on file names.','Stop'],
 ['inside',{available:true,active:true,done:0,total:14,seconds:112000,heard:0,since:700},'Transcribing 0 of 14 (~5%), about 4 h left, first guess. Until then, the list is based on file names.','Stop'],
 ['slept',{available:true,active:true,done:13,total:14,seconds:112000,heard:104000,speed:8,since:90000},'Transcribing 13 of 14 (~99%), a few minutes left. Until then, the list is based on file names.','Stop'],
 ['unplugged',{available:true,active:true,done:0,total:0},'Waiting for the folder with the recordings. Is the drive connected?','Stop'],
 ['sorting',{available:true,active:true,done:14,total:14},'Everything is transcribed. I’m sorting the recordings now.','Stop'],
 ['documents',{available:true,active:true,done:14,total:14,step:{name:'documents',done:40,total:300}},'The transcripts are done. Reading documents 40 of 300, then I check the sound.','Stop'],
 ['sound-new',{available:true,active:true,done:14,total:14,step:{name:'sound',done:0,total:14}},'The transcripts are done. Checking the sound 0 of 14, then I sort the recordings.','Stop'],
 ['sound',{available:true,active:true,done:13,total:14,step:{name:'sound',done:5,total:14,seconds:100000,heard:40000,speed:10,since:0}},'The transcripts are done. Checking the sound 5 of 14 (~40%), about 1.5 h left, then I sort the recordings.','Stop'],
 ['last-step',{available:true,active:true,done:14,total:14,step:{name:'sorting',total:14}},'Everything is read. I’m sorting the 14 recordings now, the last step.','Stop'],
 ['sorting-failed',{available:true,failed:true,done:14,total:14},'Everything is transcribed, but a problem stopped the steps after it. Finished transcripts are kept.','Try again'],
 ['stopped',{available:true,done:5,total:14},'Stopped at 5 of 14. Finished transcripts are kept.','Continue'],
 ['stopped-early',{available:true,stopped:true,done:0,total:14},'Stopped at 0 of 14. Finished transcripts are kept.','Continue'],
 ['failed',{available:true,failed:true,done:5,total:14},'A problem stopped the transcription at 5 of 14. Finished transcripts are kept.','Try again'],
 ['refused',{available:true,failed:true,problem:'Share the folder with reader@example.org.'},'The transcription could not start. Share the folder with reader@example.org.','Try again'],
 ['ready',{ready:true},'Transcripts are ready. The recordings are sorted.','Show results'],
]){
 await page.evaluate(s=>window.accept('transcription',s),state);
 assert.equal(await page.locator('#basis').textContent(),text);
 assert.equal(await page.locator('#transcribe').textContent(),button);
 assert.equal(await page.locator('#transcribe').isHidden(),!button);
 await page.screenshot({path:'checks/state-'+name+'.png'});
}
await page.waitForTimeout(330);
await page.screenshot({path:'checks/documents.png'});
await page.getByText('2 episodes with documents only').click();
assert.equal((await visible()).length,4);
await page.locator('.episode-row').last().click();
assert.equal(await page.locator('#episodeTitle').textContent(),'Script 2');
await page.keyboard.press('Escape');
await page.evaluate(()=>window.accept('data',{...window.harbour,indexed:true}));
assert(await page.locator('#transcribe').isHidden());
assert.equal(await page.locator('.moment .day').first().textContent(),'FILES 1–4');
await page.locator('.period').first().click();
assert.deepEqual(await visible(),['01 Harbour 1']);
assert(await page.locator('#rows details').isHidden());
assert.deepEqual(errors,[]);
}finally{await browser.close()}
})().catch(err=>{console.error(err.stack);process.exit(1)});
