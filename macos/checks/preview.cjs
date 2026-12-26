const {chromium}=require('playwright'),path=require('path'), {pathToFileURL}=require('url'),assert=require('assert');
(async()=>{
const browser=await chromium.launch({executablePath:process.env.CHROME||'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',headless:true,args:['--disable-gpu','--disable-background-networking']});
try {
for(const [width,height] of [[1500,917],[1200,780],[710,580],[390,810]]){
const page=await browser.newPage({viewport:{width,height},offline:true,reducedMotion:width===710?'reduce':'no-preference'});
const errors=[];page.on('pageerror',e=>{errors.push(e.message);console.log(e.stack)});
page.setDefaultTimeout(2500);await page.goto(pathToFileURL(path.resolve('web/index.html')).href);
await page.evaluate(()=>document.fonts.ready);
await page.evaluate(()=>{
 const sample={title:'North & South',stamp:'21 Dec 2026 · 13:15',tracks:8,docs:7,indexed:true,unknown:0,
 rows:['The last ferry','Live wire','Tracks in the sand','The long winter','Off the map','Second attempt','On the coast'].map((n,i)=>({name:n,code:'S2E'+(i+1),status:i<5?'Mastered':i===5?'Check version':'Check takes',count:i===4?2:1,files:['demo.wav'],script:'Script.txt',note:i===5?'Another version continues here.':'A master is available.',date:'2026-11-'+(10+i*3),seconds:[2650,1230,1900,2120,3050,910,1560][i]})),
 types:[['Studio',5300,'#f3f0e7'],['Interview',4100,'#161614'],['Field',2620,'#e4d9bd'],['Ambience',1400,'#8e8b83']].map(([label,seconds,colour])=>({label,seconds,colour,kind:label.toLowerCase(),devices:[[seconds*.54,seconds*.12],[seconds*.34]]}))};
 sample.timeline=sample.rows.map((r,i)=>({...r,name:i===4?'Take 1.wav':r.files[0],row:i,kind:i%2?'Interview':'Studio',outside:i===1}));
 sample.rows[4].files=['Take 1.wav','Take 2.wav'];
 sample.timeline[4].seconds=1800;
 sample.timeline.push({...sample.timeline[4],name:'Take 2.wav',seconds:1250,date:'2026-11-23'});
 sample.timeline.forEach((t,i)=>{t.id=String(i).padStart(16,'0')});
 sample.rows[5].note='Another version continues here. Check whether a second part is planned.';
 sample.rows[5].links={'A longer version of the script with additional paragraphs and a sign-off.txt':'SampleScript123'};
 sample.rows[5].script='A longer version of the script with additional paragraphs and a sign-off.txt';
 const catalog={key:'1',title:sample.title,episodes:7,checks:2,tracks:8,stamp:sample.stamp,indexed:true};
 const titles=['Sound Atlas','Daybreak','At the harbour','Listening Room','Frequency','Deep Water','East & West','Night Shift'];
 const list=[catalog,...titles.map((title,i)=>({...catalog,key:String(i+2),title,checks:i%3,episodes:i+2}))];
 let removed;
 let picked=false;
 window.webkit={messageHandlers:{av:{postMessage(a){
   if(a==='docs'||a==='audio'){picked=true;window.accept('picked',{field:a,value:'Sample folder'})}
   else if(a==='drive:SampleFolder123'){picked=true;window.accept('picked',{field:'docs',value:'Google Drive · …der123'})}
   else if(a==='scan')picked?window.accept('error','No audio found.'):window.accept('folderNeeded',true);
   else if(a.startsWith('remove:')){
     const index=list.findIndex(p=>p.key===a.slice(7));
     removed={index,entry:list.splice(index,1)[0]};
     window.accept('projects',list);window.accept('removed',true);
   }
   else if(a==='undoRemove'){list.splice(removed.index,0,removed.entry);window.accept('projects',list)}
   else if(a.startsWith('play:'))window.accept('playback',{id:a.split(':')[1],playing:true,time:+a.split(':')[2]});
   else if(a.startsWith('aaf:'))window.accept('aaf',{saved:2,clock:true});
   else if(a.startsWith('google'))window.googleAction=a;
   else if(a.startsWith('open:'))window.openedDocument=a;
   else if(a==='pause'){window.paused=(window.paused||0)+1;window.accept('playback',{id:'0000000000000005',playing:false,time:410})}
   else if(a.startsWith('detail:'))setTimeout(()=>window.accept('detail',{id:a.slice(7),playable:true,about:['Host recording by Person A for episode 6.','Full recording of script: S02E01 The last ferry'],match:.94,voices:['Person A'],
     facts:[['Quality','4/5'],['Room','Dry']],peaks:Array.from({length:480},(_,i)=>Math.abs(Math.sin(i/9))),
     segments:[[0,8,'We start with the harbour.',true],[400,408,'Let me take that again.',false],[500,508,'Now with word times.',true,[500.2,501,506.31,507]]]}),5);
   else if(a==='project:1')window.accept('data',sample);
 }}}};
 window.accept('projects',list);
});
async function shot(name){
 await page.waitForTimeout(300);
 assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'layout overflow '+name+width);
 await page.screenshot({path:'checks/'+name+width+'.png',fullPage:true});
}
await shot('start');
assert.equal(await page.locator('#docs svg,#audio svg').count(),0);
assert.equal(await page.locator('.left #archive').count(),0);
const newProject=page.getByRole('button',{name:'New project',exact:true});
const openProject=page.getByRole('button',{name:'Open project',exact:true});
const button=await newProject.boundingBox();
await newProject.click();await page.mouse.move(8,8);await shot('hint');
const hint=await page.locator('#folderHint').boundingBox();
assert(hint.x>button.x+button.width && hint.x+hint.width<=width);
assert.equal(await page.locator('#folderHint').textContent(),'Choose a folder first.');
assert(await page.locator('#message').isHidden());
assert.deepEqual(await newProject.boundingBox(),button);
if(width===1200)await page.waitForFunction(()=>!document.querySelector('#folderHint').textContent,null,{timeout:3500});
await page.locator('#drive').click();await shot('drive');
assert(await page.locator('#googleLine').isHidden());
for(const [state,action] of [['waiting','Start again'],['on','Disconnect'],['off','Connect Google']]){
 await page.evaluate(s=>window.accept('google',s),state);
 assert.equal(await page.locator('#google').textContent(),action);
 await shot('google-'+state);
}
await page.locator('#google').click();
assert.equal(await page.evaluate(()=>window.googleAction),'google');
await page.locator('#driveLink').fill('https://drive.google.com.other.example/drive/folders/SampleFolder123');
await page.keyboard.press('Enter');
assert(await page.locator('#driveEntry').isVisible());
await page.locator('#driveLink').fill('https://drive.google.com/drive/u/1/folders/SampleFolder123?usp=sharing');
await page.keyboard.press('Enter');
await page.locator('#docs small').getByText(/Google Drive/).waitFor();
await page.evaluate(()=>window.accept('driveError','Check the folder link and give reader@example.org Viewer access in Google Drive.'));
assert(await page.locator('#driveError').isVisible());
await page.keyboard.press('Escape');
assert(await page.locator('#driveError').isHidden());
const photo=await page.locator('#photo').boundingBox();
await page.mouse.click(photo.x+photo.width*.75,photo.y+photo.height*.33);
await page.locator('#drawer').waitFor({state:'visible'});
assert(await page.locator('#close').isHidden());
assert(await page.locator('#docs').isHidden());
await page.keyboard.press('Escape');
assert(await page.locator('#drawer').isVisible());
await page.locator('#addProject button').click();
await page.locator('#drawer').waitFor({state:'hidden'});
await page.locator('#docs').focus();await page.keyboard.press('Enter');
assert(await page.locator('#docs small').textContent());
await page.evaluate(()=>{
  window.accept('busy',true);
  window.accept('progress',{phase:'drive',done:12});
});
assert.equal(await page.locator('#checkCount').textContent(),'12 found');
assert.equal(await page.locator('#checkLine').getAttribute('aria-valuenow'),null);
assert(await openProject.isHidden());
await page.evaluate(()=>window.accept('progress',{phase:'audio',done:2,total:24,elapsed:.5}));
assert.equal(await page.locator('#checkCount').textContent(),'2 / 24 recordings');
await page.evaluate(()=>window.accept('progress',{phase:'audio',done:8,total:24,elapsed:15,scripts:true}));
await shot('checking');
assert.equal(await page.locator('#checkLine').getAttribute('aria-valuenow'),'8');
assert.equal(await page.locator('#checkLine').getAttribute('aria-valuemax'),'24');
assert.match(await page.locator('#checkCount').textContent(),/8 \/ 24 recordings · about 30 s left/);
assert(await page.evaluate(()=>document.querySelector('#checking .check-copy').getBoundingClientRect().bottom<=document.querySelector('#photo').getBoundingClientRect().bottom));
await page.evaluate(()=>window.accept('progress',{phase:'overview',done:62,total:100}));
await shot('assembling');
assert.equal(await page.locator('#checkCount').textContent(),'62% · Building timeline');
assert.equal(await page.locator('#checkLine').getAttribute('aria-valuenow'),'62');
assert(await page.locator('#checkLine').evaluate(l=>Math.abs(l.firstElementChild.getBoundingClientRect().width/l.clientWidth-.62)<.01));
await page.evaluate(()=>window.accept('driveError','Folder unavailable.'));
assert(await page.locator('#checking').isHidden());
await page.keyboard.press('Escape');
await newProject.click();await page.getByText('No audio found.').waitFor();
await page.locator('#archive').click();await shot('drawer');
if(width>670){
  const diffs=await page.evaluate(()=>{
    const top=s=>document.querySelector(s).getBoundingClientRect().top;
    return [['.left header','.drawer-head'],['.intro','#drawer h2'],['.intro i','#drawer h2 i'],['.chooser','#projects']].map(([a,b])=>Math.abs(top(a)-top(b)));
  });
  assert(diffs.every(d=>d<1),'alignment '+diffs);
}
const drawer=page.locator('#drawer');
if(width>670){
  await drawer.evaluate(d=>{
    const row=d.querySelectorAll('.project-entry')[1];
    d.scrollTop+=row.getBoundingClientRect().top-document.querySelector('.chooser').getBoundingClientRect().top-14;
  });
  await shot('snapped');
  const row=await page.locator('.project-entry').nth(1).boundingBox();
  const guide=await page.locator('.chooser').boundingBox();
  assert(Math.abs(row.y-guide.y)<1.1,'project snap '+width+' '+row.y+' vs '+guide.y);
  await drawer.evaluate(d=>d.scrollTop=0);
}
const leftTop=(await page.locator('.intro').boundingBox()).y;
const rect=await drawer.boundingBox();
await page.mouse.move(rect.x+rect.width/2,rect.y+100);
await page.mouse.wheel(0,height*.68);
await page.waitForFunction(()=>document.querySelector('#drawer h2').getBoundingClientRect().bottom<=0);
assert.equal((await page.locator('.intro').boundingBox()).y,leftTop);
assert.equal(await page.evaluate(()=>document.querySelector('#projects').scrollTop),0);
await shot('scrolled');
const remove=page.getByRole('button',{name:'Remove Daybreak from list'});
assert.equal(await remove.textContent(),'×');
await remove.click();
assert.equal(await page.locator('.project').count(),8);
assert.equal(await page.locator('#projectList').getByText('Daybreak').count(),0);
assert(await page.locator('#projectUndo').isVisible());
await shot('undo');
const undo=await page.locator('#projectUndo').boundingBox();
assert(undo.x>=0&&undo.x+undo.width<=width,'undo fits');
assert(Math.abs(undo.x+undo.width/2-width/2)<1,'undo centred');
assert(await page.evaluate(()=>getComputedStyle(document.querySelector('#undoRemove i')).fontFamily.includes('Italic')));
await page.locator('#undoRemove').click();
assert(await page.locator('#projectUndo').isHidden());
assert.equal(await page.locator('.project').count(),9);
assert(await page.locator('.project').nth(2).getByText('Daybreak').isVisible());
await drawer.evaluate(d=>d.scrollTop=d.scrollHeight);
const end=await page.locator('.project-entry').last().boundingBox();
assert(end.y>=0&&end.y+end.height<=height+1,'last project reachable');
await drawer.evaluate(d=>d.scrollTop=d.scrollHeight);await shot('add');
await newProject.click();assert(await page.locator('.intro').isVisible());
await page.locator('#startHome').click();assert(await drawer.isVisible());
const all=await page.evaluate(()=>{
  const kept=[...document.querySelector('#projectList').childNodes],seen=[];
  for(const n of [1,0]){
    window.accept('projects',[{key:'1',title:'Harbour',episodes:1,checks:0,tracks:3,stamp:'25 Dec 2026 · 09:28',indexed:true}].slice(0,n));
    seen.push(getComputedStyle(document.querySelector('.left')).visibility);
  }
  document.querySelector('#projectList').replaceChildren(...kept);
  return seen;
});
assert.deepEqual(all,['hidden','visible'],'one project is enough, none brings the welcome back');
await drawer.evaluate(d=>d.scrollTop=0);
await page.locator('.project').first().click();await shot('board');
const colours=()=>page.evaluate(()=>['#start','#drawer','#board'].map(s=>getComputedStyle(document.querySelector(s)).color));
const day=await colours(),shade=page.locator('#overview .shade');
await shade.click();await shot('night');
assert.equal(await shade.getAttribute('aria-pressed'),'true');
assert.deepEqual(await colours(),[day[0],day[1],'rgb(243, 240, 231)'],'dark project, start page and list as before');
await shade.click();assert.deepEqual(await colours(),day,'back to light');
await page.evaluate(()=>{
  const p=(title,more)=>({key:title,title,episodes:9,checks:0,tracks:23,stamp:'25 Dec 2026 · 09:28',indexed:false,...more});
  const run=(done,total)=>({transcription:{available:true,active:true,done,total}});
  window.moving=[p('Harbour',run(9,36)),p('Island',run(36,36)),p('Ferry',run()),p('Coast',run(0,0)),p('Drive',run(0,8)),p('Long',{transcription:{available:true,active:true,done:0,total:23,seconds:230000,since:575}}),p('Sound',{transcription:{available:true,active:true,done:14,total:14,step:{name:'sound',done:5,total:14,seconds:100000,heard:40000,speed:10,since:0}}}),p('Sorted',{transcription:{available:true,active:true,done:14,total:14,step:{name:'sorting',total:14}}}),p('Lighthouse',{transcription:{available:true,done:9,total:36}}),p('Storm',{indexed:true,checks:2})];
});
const moved=await page.evaluate(()=>{
  const kept=[...document.querySelector('#projectList').childNodes];
  window.accept('projects',window.moving);
  const seen=[...document.querySelectorAll('.project')].map(n=>n.querySelector('.facts').innerText.replace(/\s+/g,' ')+' | '+(n.querySelector('.progress span')?.style.transform??'none'));
  document.querySelector('#projectList').replaceChildren(...kept);
  return seen;
});
assert.deepEqual(moved.map(t=>t.split(' | ')[1]),['scaleX(0.25)','scaleX(1)','','scaleX(0)','','scaleX(0.02)','scaleX(0.4)','','none','none']);
assert(moved[0].includes('Transcribing 9 of 36')&&moved[5].includes('~2%')&&moved[6].includes('Checking the sound 5 of 14 · ~40% · about 1.5 h left')&&moved[7].includes('Sorting 14 recordings · last step')&&moved[8].includes('Stopped at 9 of 36')&&moved[9].includes('2 to review'),moved.join());
assert(await page.locator('#transcribe').isHidden());
assert(await page.locator('#basis').isHidden());
assert.equal(await page.locator('#rows details').count(),0);
await page.evaluate(()=>window.accept('transcription',{available:false,missing:2}));
assert.equal(await page.locator('#basis').textContent(),'2 recordings have no transcript.');
await page.evaluate(()=>window.accept('transcription',{available:false}));
assert(await page.locator('#basis').isHidden());
await page.evaluate(()=>{
  window.accept('busy',true);
  window.accept('progress',{phase:'audio',done:8,total:24,elapsed:15,scripts:true});
});
await shot('refreshing');
assert(await page.locator('#board #checking').isVisible());
await page.evaluate(()=>window.accept('error','Folder unavailable.'));
assert(await page.locator('#checking').isHidden());
await page.evaluate(()=>window.accept('error',''));
const latest=await page.locator('.moment.latest').boundingBox();
assert(Math.abs(latest.x+latest.width/2-width/2)<2,'latest position '+JSON.stringify(latest));
assert(await page.locator('.today').isVisible());
await page.locator('.episode-row').nth(4).click();
await page.locator('#heads [aria-current]').getByText('Take 2.wav').waitFor();
await page.keyboard.press('Escape');
await page.locator('.episode-row').nth(5).click();await shot('detail');
assert(await page.locator('#listing').evaluate(l=>l.inert));
assert.equal(await page.locator('#episodeTitle').textContent(),'Second attempt');
await page.locator('.part.active .envelope').waitFor();
assert.equal(await page.locator('#transcript .line').count(),3);
await page.locator('#files .file').first().click();
assert.equal(await page.evaluate(()=>window.openedDocument),'open:SampleScript123');
await page.getByRole('button',{name:/Export 1 track \(AAF\)/}).click();
await page.getByText('AAF saved, 2 tracks in sync. Some positions are only estimated by clock.').waitFor();
if(width>670){
  const tops=await page.evaluate(()=>['#heads .file.head','#lanes .track:not(.script)'].map(s=>[...document.querySelectorAll(s)].map(n=>[n.getBoundingClientRect().top,n.getBoundingClientRect().height].map(Math.round))));
  assert.equal(tops[0].length,1);
  assert.deepEqual(tops[0],tops[1],'files level with their lanes');
}
assert.deepEqual(await page.locator('#story p').allTextContents(),['Host recording by Person A for episode 6.','Check version','Full recording of script: S02E01 The last ferry','Only take, 1 passage leaves the script','Another version continues here. Check whether a second part is planned']);
assert.equal(await page.locator('#story .accent').textContent(),'Check version');
if(width>1000){
  // The page never scrolls, whatever the window height: the waveform gives way first.
  for(const height of [620,760,1000]){
    await page.setViewportSize({width,height});
    const fits=await page.evaluate(()=>[episode.scrollHeight<=episode.clientHeight,document.querySelector('.part.active .envelope').getBoundingClientRect().height>30,lanes.getBoundingClientRect().bottom<=innerHeight&&stage.getBoundingClientRect().bottom<=lanes.getBoundingClientRect().top]);
    assert.deepEqual(fits,[true,true,true],'fits '+width+' x '+height);
  }
}
// Pinching zooms waveform, tracks and time scale.
const scaleText=()=>page.locator('#lanes .scale').textContent(),whole=await scaleText();
const body=await page.locator('#lanes .track-body').first().boundingBox();
await page.mouse.move(body.x+body.width*.25,body.y+body.height/2);
await page.locator('#lanes .track-body').first().dispatchEvent('wheel',{ctrlKey:true,deltaY:-70,clientX:body.x+body.width*.25,bubbles:true,cancelable:true});
await page.getByRole('button',{name:'Show all'}).waitFor();
assert.notEqual(await scaleText(),whole);
// Scrolling moves the zoomed stretch and takes the transcript along, not the position.
if(width>1000){
  const at=await page.getByRole('slider').getAttribute('aria-valuenow'),before=await scaleText();
  await page.locator('#wave .active').hover();
  await page.mouse.wheel(0,200);
  await page.waitForFunction(t=>document.querySelector('#lanes .scale').textContent!==t,before);
  assert.equal(await page.getByRole('slider').getAttribute('aria-valuenow'),at);
  assert(await page.locator('.cursor').isHidden(),'no line at the edge for a position outside');
}
await page.getByRole('button',{name:'Show all'}).click();
await page.waitForFunction(t=>document.querySelector('#lanes .scale').textContent===t,whole);
// A click on a track, the script bar or the note below goes to that moment, the transcript shows the passage in red.
await page.locator('#lanes .track-body').last().click({position:{x:30,y:4}});
assert.notEqual(await page.getByRole('slider').getAttribute('aria-valuenow'),'400');
await page.getByRole('button',{name:/Click for the next one/}).click();
assert.equal(await page.getByRole('slider').getAttribute('aria-valuenow'),'400');
assert.equal(await page.locator('#transcript [aria-current] .off').textContent(),'Let me take that again.');
await page.getByRole('button',{name:/^00:06:40 – said/}).focus();
assert.match(await page.locator('#offScript').textContent(),/not in the script: “Let me take that again/);
await page.keyboard.press('Enter');
assert.equal(await page.locator('#transcript [aria-current]').getByText('Let me take that again.').count(),1);
// A click on a word jumps there while the recording plays on. A pause inside the passage must not push the word away.
await page.evaluate(()=>accept('playback',{id:opened.track.id,playing:true,time:100}));
await page.locator('#transcript .word',{hasText:'take'}).click();
const jumped=await page.evaluate(()=>[opened.playing,opened.time]);
assert(jumped[0]&&jumped[1]>401&&jumped[1]<405,'word '+jumped);
assert.equal(await page.evaluate(()=>wordTime({peaks:Uint8Array.from({length:400},(_,i)=>i<100||i>=300?200:1)},0,4,.5)),3);
// With stored word times the click lands exactly there, without an estimate.
await page.locator('#transcript .word',{hasText:'word'}).click();
// The recording is playing, so the line may already have moved on by a few milliseconds.
assert(Math.abs(await page.evaluate(()=>opened.time)-506.31)<.1);
await page.evaluate(()=>{accept('playback',{id:opened.track.id,playing:false,time:400});seek(400)});
const position=page.getByRole('slider');
assert.equal(await position.getAttribute('aria-valuenow'),'400');
await position.press('ArrowRight');
assert.equal(await position.getAttribute('aria-valuenow'),'405');
await page.keyboard.press(' ');
await page.keyboard.press(' ');
assert.equal(await position.getAttribute('aria-valuenow'),'410');
await page.locator('#all').focus();
await page.keyboard.press(' ');
assert(await page.locator('#episode').isVisible(),'space plays instead of pressing a button');
await page.evaluate(()=>window.accept('playback',{id:'0000000000000005',playing:true,time:2}));
assert.equal(await page.locator('#transcript [aria-current]').getByText('We start with the harbour.').count(),1);
// Between two reports the line keeps moving, and it stops with the playback.
const glide=()=>page.evaluate(()=>+document.getElementById('wave').style.getPropertyValue('--at'));
const reported=await glide();
await page.waitForTimeout(120);
const counted=await glide();
assert(counted>reported,'smooth position');
// Zoomed in, the line comes to the middle and the recording moves below it, without drawing it anew.
const middle=await page.evaluate(async()=>{
  const wait=ms=>new Promise(r=>setTimeout(r,ms)),say=(time,playing=true)=>window.accept('playback',{id:'0000000000000005',playing,time});
  say(100,false);
  windowAt(90,40);
  await wait(60);
  const body=document.querySelector('#lanes .track-body');
  opened.follow={};
  for(let i=0;i<8;i++){say(100+i/10);await wait(100)}
  const share=()=>+byId('wave').style.getPropertyValue('--at'),centered=share(),same=body.isConnected;
  byId('wave').querySelector('.active').dispatchEvent(new WheelEvent('wheel',{deltaX:60,bubbles:true,cancelable:true}));
  await wait(60);
  const away=share();
  zoomTo(null);
  await wait(60);
  return [centered,same,away];
});
// Pinching at the far edge still aims at the line, also when it was scrolled out of view.
const aimed=await page.evaluate(async()=>{
  const wait=ms=>new Promise(r=>setTimeout(r,ms)),share=()=>+byId('wave').style.getPropertyValue('--at'),out=[];
  const pinch=async n=>{for(let i=0;i<n;i++)byId('wave').querySelector('.active').dispatchEvent(new WheelEvent('wheel',{ctrlKey:true,deltaY:-30,clientX:9999,bubbles:true,cancelable:true}));await wait(60);out.push(share())};
  window.accept('playback',{id:'0000000000000005',playing:false,time:700});
  await pinch(12);
  windowAt(opened.zoom[1]+100,opened.zoom[1]-opened.zoom[0]);
  await pinch(1);
  await pinch(6);
  zoomTo(null);
  await wait(60);
  return out;
});
assert(Math.abs(aimed[0]-.5)<.05&&aimed[1]>0&&aimed[1]<1&&Math.abs(aimed[2]-.5)<.1,'zoom aims at the line '+aimed);
assert(Math.abs(middle[0]-.5)<.02&&middle[1]&&middle[2]<.48,'line in the middle '+middle);
await page.evaluate(()=>window.accept('playback',{id:'0000000000000005',playing:false,time:2}));
const stopped=await glide();
await page.waitForTimeout(80);
assert.equal(await glide(),stopped);
await page.evaluate(()=>window.accept('playback',{id:'0000000000000005',playing:true,time:2}));
await page.keyboard.press('Escape');
await page.waitForTimeout(240);
const rail=page.locator('.rail');
const pos=await rail.evaluate(r=>[r.scrollLeft,r.clientWidth,r.scrollWidth]);
assert(pos[0]>0 && pos[2]>pos[1] && Math.abs(pos[1]-width)<2,JSON.stringify(pos));
await rail.focus();await page.keyboard.press('ArrowLeft');
await page.waitForFunction(x=>document.querySelector('.rail').scrollLeft<x,pos[0]);
const moments=rail.locator('.moment');
await moments.nth(6).click();
await shot('episode');
assert.equal(await page.locator('#episodeTitle').textContent(),'Second attempt');
if(width>1000){
  const columns=await page.evaluate(()=>['facts','stage','transcript'].map(id=>document.getElementById(id).getBoundingClientRect().left));
  assert(columns[0]<columns[1]&&columns[1]<columns[2],'three columns '+columns);
  const name=await page.locator('#all b').evaluate(b=>b.getBoundingClientRect().left);
  assert(Math.abs(name-columns[1])<1,'project name above the title '+name+' '+columns[1]);
}
assert.equal(await page.locator('#files .file,#heads .file').count(),2);
assert.match(await page.locator('#facts dl').textContent(),/^Length(\d+:)?\d\d:\d\dQuality/);
const note=page.locator('#story');
await note.hover();
await page.mouse.wheel(80,0);
await page.waitForTimeout(60);
assert.equal(await page.locator('#episodeTitle').textContent(),'Second attempt','swiping stays in the recording');
const active=page.locator('#heads [aria-current] b');
await page.keyboard.press('ArrowLeft');
assert.equal(await page.locator('#episodeTitle').textContent(),'Off the map');
assert.equal(await active.textContent(),'Take 2.wav');
await page.keyboard.press('ArrowRight');
assert.equal(await page.locator('#episodeTitle').textContent(),'Second attempt');
await page.keyboard.press('ArrowRight');
await page.keyboard.press('ArrowRight');
assert.equal(await page.locator('#episodeTitle').textContent(),'On the coast');
await page.keyboard.press('Escape');
await moments.nth(4).click();
assert.equal(await active.textContent(),'Take 1.wav');
assert.deepEqual(await page.locator('#heads .state').allTextContents(),['Take 1 · 00:30:00','Take 2 · 00:20:50']);
await page.locator('#lanes .track-body').nth(1).click();
assert.equal(await active.textContent(),'Take 2.wav');

// The space bar plays what is framed: the shown file, or after a click on the tracks all synced ones. M mutes one there.
const sent=await page.evaluate(()=>{
  const [a,b]=opened.row.recordings,post=window.webkit.messageHandlers.av.postMessage,messages=[],states=[];
  a.session=b.session='s';
  openEpisode(opened.row,a);
  details.set(a.id,{...detailOf(a),playable:true,session:[{id:a.id,offset:0,by:'reference'},{id:b.id,offset:2.5,by:'sound'}]});
  details.set(b.id,{...detailOf(b),playable:true});
  fillFile();
  window.webkit.messageHandlers.av.postMessage=m=>{
    messages.push(m);
    if(/^(play|pause)/.test(m))accept('playback',{id:a.id,playing:m!=='pause',time:10});
  };
  moveTo(10);
  const boxes=[...document.querySelectorAll('#lanes .region')].map(r=>[r.style.left,r.style.width].map(parseFloat));
  const lane=document.querySelector('#lanes .partner .track-body'),mute=document.querySelectorAll('#lanes .mute')[1];
  const state=()=>states.push(['alone','together','playing'].filter(c=>episode.classList.contains(c)).join(' '));
  const click=node=>{const box=node.getBoundingClientRect();node.dispatchEvent(new MouseEvent('click',{bubbles:true,clientX:box.left+box.width/2}));state()};
  mute.click();
  state();
  togglePlayback();state();togglePlayback();state();
  click(lane);
  mute.click();
  togglePlayback();state();togglePlayback();state();
  click(document.querySelector('.part.active'));
  togglePlayback();state();
  const button=lane.getAttribute('aria-label'),sentBefore=messages.length;
  // Another track of the recording keeps zoom, stretch and moment: 20 s here are 17.5 s in the one that started 2.5 s later.
  details.get(b.id).session=detailOf(a).session;
  const show=()=>[opened.track.id,opened.time,opened.zoom,document.querySelector('#lanes .scale').textContent,byId('lanes').style.getPropertyValue('--now')];
  zoomTo([15,35]);moveTo(20,false);drawTracks();
  const switched=[show()];
  openEpisode(opened.row,b);switched.push(show());
  openEpisode(opened.row,a);switched.push(show());
  zoomTo(null);
  detailOf(a).session[1].by='';
  drawTracks();
  const unsynced=!!document.querySelector('#lanes [role=button]');
  detailOf(a).session[1].by='sound';
  details.get(b.id).session=detailOf(a).session;
  openEpisode(opened.row,b);
  playTogether(1202.5+100);
  const over=messages.at(-1);
  togglePlayback();
  messages.length=sentBefore;
  window.webkit.messageHandlers.av.postMessage=post;
  a.session=b.session=undefined;
  details.delete(a.id);details.delete(b.id);
  return {switched,a:a.id,b:b.id,unsynced,states,button,over,boxes,messages};
});
assert.equal(sent.unsynced,false);
const [first,second,again]=sent.switched;
assert.deepEqual([first[1],second[1]],[20,17.5]);
assert.deepEqual(second.slice(2),first.slice(2),'the stretch stays');
assert.equal(first[4],'0.25');
assert.deepEqual(again,first);
// Each box is as long as its recording: 30:00 from 0 and 20:50 from 2.5 s, on an axis of 30:00.
assert.deepEqual(sent.boxes.map(b=>b.map(n=>+n.toFixed(1))),[[0,100],[.1,69.4]]);
// Three microphones with their own start and end: only they have lanes, all of them play. The other take stays in the list.
const three=await page.evaluate(()=>{
  const was=[ordered,opened],messages=[],post=window.webkit.messageHandlers.av.postMessage;
  const mic=(id,session,seconds)=>({id,name:id,session,seconds,row:0,date:'2026-01-16',code:''});
  const [a,other,b,c]=ordered=[mic('a','s',60),mic('other','t',90),mic('b','s',40),mic('c','s',70)];
  details.set('a',{playable:true,session:[{id:'a',offset:0,by:'reference'},{id:'b',offset:5,by:'sound'},{id:'c',offset:-3,by:'sound'}]});
  for(const id of ['b','c'])details.set(id,{playable:true});
  opened={...opened,track:a,together:true,muted:new Set()};
  window.webkit.messageHandlers.av.postMessage=m=>messages.push(m);
  startPlayer(10);
  window.webkit.messageHandlers.av.postMessage=post;
  const lanes=laneTracks(a).map(t=>t.id);
  [ordered,opened]=was;
  for(const id of ['a','b','c'])details.delete(id);
  return {lanes,play:messages.at(-1)};
});
assert.deepEqual(three,{lanes:['a','b','c'],play:'play:a:10:b@5:c@-3'});
// Sound leads: a camera hangs below, also when it is listed first, and does not stretch the axis on either side.
const camera=await page.evaluate(()=>{
  const was=[ordered,opened],track=(id,seconds,video)=>({id,name:id,session:'s',seconds,video,row:0,date:'2026-01-16',code:''});
  const [film,a,b]=ordered=[track('film',300,true),track('a',100),track('b',80)];
  const session=[{id:'a',offset:0,by:'reference'},{id:'b',offset:5,by:'sound'},{id:'film',offset:-60,by:'sound'}];
  opened={...opened,track:film,time:0,zoom:null};
  const {base,length,full,tracks}=sessionAxis(a,{session});
  details.set('film',{session});
  const seen={lanes:laneTracks(a).map(t=>t.id),axis:[base,length,full],early:inside(-50,20),before:trackState(tracks.find(t=>t.track===film),{session},base,length)};
  details.delete('film');
  [ordered,opened]=was;
  return seen;
});
assert.deepEqual(camera.lanes,['a','b','film']);
assert.deepEqual(camera.axis,[0,100,100]);
assert.equal(camera.early,-50,'the opened camera can be zoomed before the sound starts');
assert.match(camera.before,/−00:01:00–00:04:00/);
const [single,joint]=['play:'+sent.a+':10','play:'+sent.a+':10:'+sent.b+'@2.5'];
// Muted, space on and off, a click on the tracks, unmuted, space off and on again, a click on the waveform, space off.
assert.deepEqual(sent.messages.map(m=>m.replace(/^(play:[^:]*:)[\d.]+/,'$110')),
  ['mute:','mute:',single,'pause','mute:'+sent.b,joint,'mute:','pause','mute:',joint,'mute:',single,'pause']);
assert.deepEqual(sent.states,['alone','alone playing','alone','together playing','together','together playing','alone playing','alone']);
assert.equal(sent.button,'Hear all tracks together');
// Past the end of the shown track the other one takes over.
assert.equal(sent.over,'play:'+sent.a+':1302.5:'+sent.b+'@2.5');
assert.equal(await page.locator('#all b').textContent(),'North & South');
await page.locator('#all').click();
assert(await page.locator('#listing').isVisible());
await page.waitForTimeout(230);
assert.equal(await page.locator('.moment:focus').count(),1);
await page.keyboard.press('Enter');assert(await page.locator('#episode').isVisible());
await page.keyboard.press('Escape');assert(await page.locator('#episode').isHidden());
await moments.nth(4).click();
await page.keyboard.press('Escape');
assert(await page.locator('#types').isHidden());assert(await page.locator('#fileTypes').isHidden());
// The Material view is only switched off, so keep it working.
await page.evaluate(()=>{document.querySelector('#types').hidden=false});
await page.locator('#types').click();await shot('types');
assert(await page.locator('#listing').isVisible());
assert(await page.locator('#board').evaluate(b=>getComputedStyle(b).backgroundColor==='rgb(22, 22, 20)'));
await page.locator('#time').click();await page.waitForSelector('.rail');
await page.locator('#types').click();
await page.locator('.episode-row').nth(5).click();await page.locator('#episode').getByText('Another version continues here.',{exact:false}).waitFor();
await page.keyboard.press('Escape');assert(await page.locator('#episode').isHidden());assert(await page.locator('#board.dark').isVisible());
assert.equal(await page.evaluate(()=>window.paused),2);
await page.locator('#reset').click();await page.waitForTimeout(250);assert(await page.locator('#start').isVisible());
assert(await page.locator('#drawer').isVisible());
await page.locator('.project').first().click();await page.waitForTimeout(250);
await page.locator('#home').click();await page.waitForTimeout(250);
assert(await page.locator('#drawer').isVisible());
assert(await page.locator('.left .intro').isHidden());
assert.deepEqual(errors,[]); console.log('passed',width);await page.close();
}
}finally{await browser.close()}
})().catch(err=>{console.error(err.stack);process.exit(1)});
